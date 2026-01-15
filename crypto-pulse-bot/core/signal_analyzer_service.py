"""
Сервис анализа сигналов. Отвечает только за анализ рынка.
"""
import asyncio
import logging
from typing import List, Optional, Dict, Any, Set
from datetime import datetime, timezone
from aiogram import Bot
from config import get_config
from core.advanced_signal_generator import AdvancedSignalGenerator
from models.trade_signal import TradeSignal, SignalType
from database import async_session, User
from sqlalchemy import select, distinct

from services.exchange_service import ExchangeService

logger = logging.getLogger(__name__)


class SignalAnalyzerService:
    """Сервис анализа торговых сигналов"""

    def __init__(self, exchange, bot: Bot = None, config=None):
        self.exchange = exchange
        self.bot = bot
        self.config = config or get_config()  # ← Получаем конфиг
        self.generator = AdvancedSignalGenerator(exchange=exchange, symbols=[], config=self.config)  # ← Передаем конфиг
        self.exchange_service = ExchangeService(exchange, self.config)  # ← Передаем конфиг

        # Кэш для оптимизации запросов
        self._symbols_cache = {
            'data': [],
            'timestamp': datetime.min
        }
        self._cache_ttl = 300  # 5 минут

    async def get_symbols_to_analyze(self, force_refresh: bool = False) -> List[str]:
        """Получить символы для анализа в зависимости от режима"""
        # Проверяем кэш
        now = datetime.now()
        if (not force_refresh and
                (now - self._symbols_cache['timestamp']).total_seconds() < self._cache_ttl and
                self._symbols_cache['data']):
            logger.debug(f"Используем кэш символов ({len(self._symbols_cache['data'])} пар)")
            return self._symbols_cache['data']

        try:
            # ✅ Используем self.config
            if self.config.SCAN_ENTIRE_MARKET:
                symbols = await self.exchange_service.get_filtered_symbols()
            else:
                symbols = await self._fetch_symbols_from_db()

            # Обновляем кэш
            self._symbols_cache['data'] = symbols
            self._symbols_cache['timestamp'] = now

            logger.info(f"Загружено {len(symbols)} пар для анализа")
            return symbols

        except Exception as e:
            logger.error(f"Ошибка получения символов: {e}")

            # Fallback на дефолтные пары
            if self._symbols_cache['data']:
                return self._symbols_cache['data']
            return self.config.default_symbols_list

    async def _fetch_symbols_from_db(self) -> List[str]:
        async with async_session() as session:
            # Получаем все пары от премиум пользователей
            result = await session.execute(
                select(distinct(User.selected_pairs))
                .where(User.status == "PREMIUM")
                .where(User.selected_pairs.isnot(None))
            )

            pairs_sets = result.scalars().all()

            # Собираем уникальные пары
            symbols = set()
            for pair_str in pairs_sets:
                if pair_str:
                    pairs = [p.strip().upper() for p in pair_str.split(",")]
                    symbols.update(pairs)

            # Если нет пар от пользователей, используем дефолтные
            if not symbols:
                symbols = set(self.config.default_symbols_list)

            # Ограничиваем для безопасности
            max_pairs = getattr(self.config, 'MAX_ANALYSIS_PAIRS', 20)
            symbols_list = list(symbols)

            # Сортируем для предсказуемости
            symbols_list.sort()

            return symbols_list[:max_pairs]

    def _validate_signal(self, signal: TradeSignal) -> bool:
        """Валидация торгового сигнала"""
        # Проверяем обязательные поля
        if not signal.tp1 or not signal.sl:
            logger.warning(f"Сигнал {signal.symbol} пропущен: отсутствует TP1 или SL")
            return False

        # Проверяем уверенность
        if signal.confidence and signal.confidence < 0.4:
            logger.debug(f"Сигнал {signal.symbol} пропущен: низкая уверенность {signal.confidence}")
            return False

        # Проверяем качество (если есть)
        quality_map = {
            'WEAK': 0, 'LOW': 1, 'MEDIUM': 2,
            'HIGH': 3, 'STRONG': 4, 'ULTRA': 5
        }

        min_quality = getattr(self.config, 'MIN_SIGNAL_QUALITY', 'MEDIUM')
        signal_quality = quality_map.get(signal.quality_rating or 'WEAK', 0)
        required_quality = quality_map.get(min_quality, 2)

        if signal_quality < required_quality:
            logger.debug(f"Сигнал {signal.symbol} пропущен: качество {signal.quality_rating} < {min_quality}")
            return False

        # Проверяем дату (не старше 2 часов)
        now = datetime.now(timezone.utc)
        signal_timestamp = signal.timestamp or now

        # Если signal.timestamp не имеет timezone, добавить его
        if signal_timestamp.tzinfo is None:
            signal_timestamp = signal_timestamp.replace(tzinfo=timezone.utc)
        else:
            # Если есть timezone, нормализуем к UTC
            signal_timestamp = signal_timestamp.astimezone(timezone.utc)

        signal_age = now - signal_timestamp
        if signal_age.total_seconds() > 7200:  # 2 часа
            logger.warning(f"Сигнал {signal.symbol} пропущен: устарел ({signal_age})")
            return False

        return True

    async def analyze_market(self) -> List[TradeSignal]:
        """
        Основной метод анализа рынка.
        Возвращает список найденных сигналов.
        """
        try:
            # 1. Получаем символы для анализа
            symbols = await self.get_symbols_to_analyze()

            if not symbols:
                logger.warning("Нет символов для анализа")
                return []

            # 2. Обновляем генератор
            self.generator.update_symbols(symbols)

            # 3. Запускаем параллельный анализ
            logger.info(f"🔍 Запуск анализа {len(symbols)} пар...")
            signals = await self.generator.run_analysis_cycle()

            # 4. Фильтруем и валидируем сигналы
            valid_signals = []
            for signal in signals:
                if signal and self._validate_signal(signal):
                    valid_signals.append(signal)

            logger.info(f"✅ Анализ завершен. Найдено {len(valid_signals)} валидных сигналов")
            return valid_signals

        except Exception as e:
            logger.error(f"❌ Ошибка анализа рынка: {e}", exc_info=True)
            return []

    async def analyze_single_pair(self, symbol: str) -> Optional[TradeSignal]:
        """Анализ конкретной пары"""
        try:
            signal = await self.generator.analyze_pair(symbol)
            if signal and self._validate_signal(signal):
                return signal
            return None
        except Exception as e:
            logger.error(f"Ошибка анализа пары {symbol}: {e}")
            return None

    async def get_market_overview(self) -> Dict[str, Any]:
        """Получить обзор рынка"""
        symbols = await self.get_symbols_to_analyze()

        return {
            'total_pairs': len(symbols),
            'pairs': symbols[:10],  # Первые 10 для отображения
            'cache_age': (datetime.now() - self._symbols_cache['timestamp']).total_seconds(),
            'cache_size': len(self._symbols_cache['data']),
            'last_update': datetime.now().isoformat()
        }