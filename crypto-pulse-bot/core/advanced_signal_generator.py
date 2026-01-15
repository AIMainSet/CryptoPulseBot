import asyncio
import logging
from typing import List, Optional, Any
import concurrent.futures
from analytics.unified_analyzer import UnifiedAnalyzer
from models.trade_signal import TradeSignal
from database import async_session, MLMarketSnapshot, save_trade_signal
from datetime import datetime, timezone
from config import get_config

logger = logging.getLogger(__name__)


class AdvancedSignalGenerator:
    def __init__(self, exchange, symbols: List[str] = None, config=None):
        self.exchange = exchange
        self.symbols = symbols or []
        self.config = config or get_config()
        self.analyzer = UnifiedAnalyzer(exchange)
        # Настраиваем семафор для ограничения параллельных запросов
        # Увеличим для сканирования всего рынка
        max_parallel = config.PARALLEL_PAIRS if not config.SCAN_ENTIRE_MARKET else min(config.PARALLEL_PAIRS * 2, 10)
        self.semaphore = asyncio.Semaphore(max_parallel)

    def update_symbols(self, symbols: List[str]):
        """Обновляет список символов для анализа с валидацией"""
        if not symbols:
            logger.warning("Передан пустой список символов")
            self.symbols = []
            return

        # Фильтруем дубликаты и проверяем формат
        unique_symbols = []
        for symbol in symbols:
            symbol = symbol.strip().upper()
            if symbol not in unique_symbols:
                # Проверка формата: XXX/XXX
                if '/' in symbol and len(symbol.split('/')) == 2:
                    unique_symbols.append(symbol)
                else:
                    logger.warning(f"Некорректный формат символа: {symbol}")

        self.symbols = unique_symbols
        logger.info(f"Символы обновлены: {len(self.symbols)} пар")

    async def run_analysis_cycle(self) -> list[Any] | list[BaseException]:
        """Параллельный анализ всех пар"""
        if not self.symbols:
            return []

        logger.info(f"🔄 Запуск анализа {len(self.symbols)} пар")

        # Создаем задачи для каждой пары
        tasks = []
        for symbol in self.symbols:
            task = asyncio.create_task(
                self._analyze_with_limit(symbol),
                name=f"analyze_{symbol}"
            )
            tasks.append(task)

        # Ожидаем завершения всех задач
        results = await asyncio.gather(*tasks, return_exceptions=True)

        # Фильтруем результаты
        signals = []
        for result in results:
            if isinstance(result, Exception):
                logger.error(f"Ошибка в задаче анализа: {result}")
            elif result:
                signals.append(result)

        logger.info(f"✅ Анализ завершен. Найдено {len(signals)} сигналов")
        return signals

    async def _analyze_with_limit(self, symbol: str) -> Optional[TradeSignal]:
        """Анализ с ограничением параллелизма"""
        async with self.semaphore:
            try:
                return await self.analyzer.analyze_symbol(symbol)
            except Exception as e:
                logger.error(f"Ошибка анализа {symbol}: {e}")
                return None

    async def analyze_pair(self, symbol: str) -> Optional[TradeSignal]:
        """Анализ одной пары (обратная совместимость)"""
        return await self._analyze_with_limit(symbol)