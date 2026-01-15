"""
Сервис отслеживания активных сигналов.
Отвечает за мониторинг цен и закрытие сигналов.
"""
import asyncio
import logging
from typing import List, Dict, Any, Optional
from datetime import datetime, timedelta

from models.trade_signal import TradeSignal, SignalType
from database import async_session, SignalHistory, close_signal_in_db
from sqlalchemy import select

logger = logging.getLogger(__name__)


async def check_signal_triggers(signal: TradeSignal, current_price: float) -> Optional[Dict[str, Any]]:
    """Проверить срабатывание триггеров для сигнала"""
    try:
        if not signal.tp1 or not signal.sl:
            return None

        is_closed = False
        result_type = ""
        result_text = ""

        # Проверка Take Profit
        if (signal.side == SignalType.BUY and current_price >= signal.tp1) or \
                (signal.side == SignalType.SELL and current_price <= signal.tp1):
            result_text = f"🎯 **TAKE PROFIT** по {signal.symbol}!\nЦена достигла {current_price}"
            result_type = "TP"
            is_closed = True

        # Проверка Stop Loss
        elif (signal.side == SignalType.BUY and current_price <= signal.sl) or \
                (signal.side == SignalType.SELL and current_price >= signal.sl):
            result_text = f"🛑 **STOP LOSS** по {signal.symbol}.\nЦена: {current_price}"
            result_type = "SL"
            is_closed = True

        if is_closed:
            return {
                'closed': True,
                'type': result_type,
                'text': result_text,
                'price': current_price,
                'signal': signal
            }

        return None

    except Exception as e:
        logger.error(f"Ошибка проверки триггеров для {signal.symbol}: {e}")
        return None


async def notify_signal_closed(trigger_result: Dict[str, Any]):
    """Уведомить премиум пользователей о закрытии сигнала"""
    try:
        async with async_session() as session:
            result = await session.execute(
                select(SignalHistory)
                .where(SignalHistory.symbol == trigger_result['signal'].symbol)
                .where(SignalHistory.status == "OPEN")
                .order_by(SignalHistory.timestamp.desc())
                .limit(1)
            )

            signal_history = result.scalar_one_or_none()

            if signal_history and signal_history.user_id:
                # Здесь можно добавить отправку уведомления конкретному пользователю
                # Пока просто логируем
                logger.info(f"Сигнал закрыт для пользователя {signal_history.user_id}: {trigger_result['text']}")

    except Exception as e:
        logger.error(f"Ошибка уведомления о закрытии: {e}")


class SignalTrackerService:
    """Сервис отслеживания активных сигналов"""

    def __init__(self, bot, exchange):
        self.bot = bot
        self.exchange = exchange
        self.active_signals: List[TradeSignal] = []
        self.is_monitoring = False

        # Кэш цен для оптимизации
        self.price_cache = {}
        self.cache_ttl = 30  # секунд

    async def load_active_signals(self) -> int:
        """Загрузить активные сигналы из базы данных"""
        try:
            async with async_session() as session:
                result = await session.execute(
                    select(SignalHistory)
                    .where(SignalHistory.status == "OPEN")
                    .order_by(SignalHistory.timestamp.desc())
                )

                db_signals = result.scalars().all()
                loaded_count = 0

                for db_signal in db_signals:
                    try:
                        # Пропускаем сигналы без SL или TP1
                        if db_signal.sl is None or db_signal.tp1 is None:
                            continue

                        # Конвертируем side
                        side = SignalType.BUY if db_signal.side.upper() == 'BUY' else SignalType.SELL

                        signal = TradeSignal(
                            symbol=db_signal.symbol,
                            side=side,
                            entry=db_signal.entry_price,
                            sl=db_signal.sl,
                            tp1=db_signal.tp1,
                            tp2=db_signal.tp2,
                            tp3=db_signal.tp3,
                            timestamp=db_signal.timestamp
                        )

                        self.active_signals.append(signal)
                        loaded_count += 1

                    except Exception as e:
                        logger.error(f"Ошибка создания сигнала из БД: {e}")
                        continue

                logger.info(f"✅ Загружено {loaded_count} активных сигналов из БД")
                return loaded_count

        except Exception as e:
            logger.error(f"❌ Ошибка загрузки сигналов из БД: {e}")
            return 0

    async def add_signal(self, signal: TradeSignal) -> bool:
        """Добавить новый сигнал в отслеживание"""
        try:
            # Проверяем дубликаты
            for existing in self.active_signals:
                if existing.symbol == signal.symbol:
                    logger.debug(f"Сигнал {signal.symbol} уже отслеживается")
                    return False

            # Проверяем обязательные поля
            if not signal.tp1 or not signal.sl:
                logger.error(f"Сигнал {signal.symbol} не содержит TP1 или SL")
                return False

            # Добавляем в список
            self.active_signals.append(signal)
            logger.info(f"✅ Сигнал {signal.symbol} добавлен в отслеживание")
            return True

        except Exception as e:
            logger.error(f"Ошибка добавления сигнала {signal.symbol}: {e}")
            return False

    async def get_current_prices(self, symbols: List[str]) -> Dict[str, float]:
        """Получить текущие цены для списка символов"""
        prices = {}

        for symbol in symbols:
            # Проверяем кэш
            cache_key = f"{symbol}_{datetime.now().minute}"  # Кэшируем по минутам

            if cache_key in self.price_cache:
                cache_data = self.price_cache[cache_key]
                if (datetime.now() - cache_data['timestamp']).total_seconds() < self.cache_ttl:
                    prices[symbol] = cache_data['price']
                    continue

            # Получаем цену с биржи
            try:
                ticker = await self.exchange.fetch_ticker(symbol)
                current_price = ticker['last']

                prices[symbol] = current_price

                # Обновляем кэш
                self.price_cache[cache_key] = {
                    'price': current_price,
                    'timestamp': datetime.now()
                }

                # Небольшая задержка для rate limits
                await asyncio.sleep(0.1)

            except Exception as e:
                logger.warning(f"Ошибка получения цены для {symbol}: {e}")
                # Используем последнюю кэшированную цену или 0
                if cache_key in self.price_cache:
                    prices[symbol] = self.price_cache[cache_key]['price']
                else:
                    prices[symbol] = 0

        return prices

    async def monitor_signals(self):
        """Основной цикл мониторинга сигналов"""
        if not self.active_signals:
            logger.debug("Нет активных сигналов для мониторинга")
            return

        try:
            # Получаем символы для запроса
            symbols = list(set([s.symbol for s in self.active_signals]))

            # Получаем цены
            prices = await self.get_current_prices(symbols)

            # Проверяем каждый сигнал
            signals_to_remove = []

            for signal in self.active_signals[:]:  # Копия списка
                symbol = signal.symbol

                if symbol not in prices or prices[symbol] == 0:
                    continue

                current_price = prices[symbol]

                # Проверяем триггеры
                trigger_result = await check_signal_triggers(signal, current_price)

                if trigger_result and trigger_result['closed']:
                    # Закрываем в БД
                    await close_signal_in_db(
                        symbol,
                        current_price,
                        trigger_result['type']
                    )

                    # Уведомляем пользователей
                    await notify_signal_closed(trigger_result)

                    # Помечаем для удаления
                    signals_to_remove.append(signal)

                    logger.info(f"Закрыт сигнал {symbol}: {trigger_result['type']}")

            # Удаляем закрытые сигналы
            for signal in signals_to_remove:
                if signal in self.active_signals:
                    self.active_signals.remove(signal)

            # Очищаем старый кэш
            self._clean_old_cache()

        except Exception as e:
            logger.error(f"Ошибка мониторинга сигналов: {e}")

    def _clean_old_cache(self):
        """Очистить старый кэш цен"""
        now = datetime.now()
        keys_to_delete = []

        for key, data in self.price_cache.items():
            if (now - data['timestamp']).total_seconds() > self.cache_ttl * 2:
                keys_to_delete.append(key)

        for key in keys_to_delete:
            del self.price_cache[key]

    def get_active_signals_info(self) -> Dict[str, Any]:
        """Получить информацию об активных сигналах"""
        return {
            'total': len(self.active_signals),
            'signals': [
                {
                    'symbol': s.symbol,
                    'side': s.side.value,
                    'entry': s.entry,
                    'tp1': s.tp1,
                    'sl': s.sl,
                    'timestamp': s.timestamp.isoformat() if s.timestamp else None
                }
                for s in self.active_signals[:10]  # Ограничиваем вывод
            ],
            'cache_size': len(self.price_cache)
        }