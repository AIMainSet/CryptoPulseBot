import logging
import asyncio
from datetime import datetime
from typing import List, Dict, Any, Optional

from config import get_config

logger = logging.getLogger(__name__)


class ExchangeService:
    """Сервис для работы с биржей"""

    def __init__(self, exchange, config=None):
        self.exchange = exchange
        self.config = config or get_config()  # Получаем конфиг

        # Инициализируем кэш
        self.symbols_cache = None
        self.cache_time = None
        self.cache_ttl = self.config.SYMBOLS_CACHE_TTL

    async def get_all_symbols(self, force_refresh: bool = False) -> List[str]:
        """Получить все торговые пары с биржи"""
        if (self.symbols_cache is not None and
                not force_refresh and
                self.cache_time and
                (datetime.now() - self.cache_time).total_seconds() < self.cache_ttl):
            return self.symbols_cache

        try:
            # Загружаем рынки
            markets = await self.exchange.load_markets()

            # Фильтруем только спотовые рынки и USDT пары
            symbols = []
            for symbol, market in markets.items():
                # Проверяем, что это спотовый рынок и торгуется
                if market.get('spot', False) and market.get('active', False):
                    # Можно добавить дополнительные фильтры, например, только USDT пары
                    if symbol.endswith('/USDT'):
                        symbols.append(symbol)

            # Сортируем по алфавиту
            symbols.sort()

            self.symbols_cache = symbols
            self.cache_time = datetime.now()

            logger.info(f"Загружено {len(symbols)} торговых пар с биржи")
            return symbols

        except Exception as e:
            logger.error(f"Ошибка загрузки символов с биржи: {e}")
            # Возвращаем кэш, если есть, иначе пустой список
            return self.symbols_cache or []

    async def get_filtered_symbols(self, min_volume_usdt: Optional[float] = None) -> List[str]:
        """Получить отфильтрованные торговые пары по минимальному объему"""
        if min_volume_usdt is None:
            min_volume_usdt = self.config.MIN_VOLUME_USDT

        all_symbols = await self.get_all_symbols()

        logger.info(f"📊 Всего пар на бирже: {len(all_symbols)}")
        logger.info(f"🔍 Фильтруем по объему > ${min_volume_usdt:,.0f}")

        # Если нет требований по объему или тестовый режим, возвращаем все
        if min_volume_usdt <= 0 or getattr(self.config, 'DEBUG_MARKET_WORKER', False):
            logger.info(f"📈 Тестовый режим, берем первые {self.config.MAX_MARKET_PAIRS} пар")
            return all_symbols[:self.config.MAX_MARKET_PAIRS]

        # Получаем тикеры для фильтрации по объему
        filtered_symbols = []
        total_to_check = min(len(all_symbols), self.config.MAX_MARKET_PAIRS * 3)

        for i, symbol in enumerate(all_symbols[:total_to_check]):
            try:
                ticker = await self.exchange.fetch_ticker(symbol)
                # Объем в USDT (quoteVolume)
                volume = ticker.get('quoteVolume', 0)
                if volume and volume >= min_volume_usdt:
                    filtered_symbols.append(symbol)
                    logger.debug(f"✅ {symbol}: ${volume:,.0f}")
                else:
                    logger.debug(f"⏭️  {symbol}: ${volume:,.0f} (низкий объем)")

                # Прогресс каждые 10 пар
                if i % 10 == 0:
                    logger.info(f"📊 Проверено {i + 1}/{total_to_check} пар, найдено {len(filtered_symbols)}")

                # Небольшая задержка, чтобы не превысить rate limit
                await asyncio.sleep(self.config.REQUEST_DELAY)

            except Exception as e:
                logger.warning(f"Ошибка получения тикера для {symbol}: {e}")
                continue

        logger.info(f"После фильтрации по объему осталось {len(filtered_symbols)} пар")

        # Ограничиваем максимальное количество пар
        max_pairs = getattr(self.config, 'MAX_MARKET_PAIRS', 50)
        result = filtered_symbols[:max_pairs]
        logger.info(f"🎯 Итоговый список для анализа: {len(result)} пар")

        return result