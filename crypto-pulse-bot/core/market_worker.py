"""
MarketWorker превращен в мгновенный сканер всего рынка.
Анализирует все пары параллельно и мгновенно отправляет сигналы.
"""
import asyncio
import logging
from datetime import datetime, timezone
from typing import Dict, Any, Optional, Set, List
from collections import deque

from aiogram import Bot
from config import get_config
from core.signal_analyzer_service import SignalAnalyzerService
from core.notification_service import NotificationService
from core.signal_tracker_service import SignalTrackerService
from models.trade_signal import TradeSignal
from database import check_and_expire_subscriptions
from services.risk_manager import RiskManager

logger = logging.getLogger(__name__)


class MarketWorker:
    """
    Мгновенный сканер всего рынка.
    Постоянно анализирует ВСЕ пары и мгновенно отправляет сигналы.
    """

    def __init__(self, bot: Bot, exchange, config=None):
        self.bot = bot
        self.exchange = exchange
        self.app_config = config or get_config()

        # Инициализация сервисов
        self.risk_manager = RiskManager()
        self.signal_analyzer = SignalAnalyzerService(exchange, bot, self.app_config)
        self.notification_service = NotificationService(bot, self.risk_manager)
        self.signal_tracker = SignalTrackerService(bot, exchange)

        # Состояние сканера
        self.is_running = False
        self.scanning_tasks: Dict[str, asyncio.Task] = {}
        self.all_market_symbols: Set[str] = set()
        self.new_symbols_queue = deque()

        # Параметры сканирования
        self.scan_interval = 60  # Сканировать каждую пару раз в 60 секунд
        self.max_parallel_scans = 15  # Максимум 15 параллельных сканирований
        self.semaphore = asyncio.Semaphore(self.max_parallel_scans)

        # Обновление списка пар каждые 5 минут
        self.symbols_update_interval = 300

        logger.info("🚀 Инициализирован мгновенный сканер всего рынка")
        logger.info(f"   • Макс. параллельных сканирований: {self.max_parallel_scans}")
        logger.info(f"   • Интервал сканирования пары: {self.scan_interval} сек")
        logger.info(f"   • Обновление списка пар: каждые {self.symbols_update_interval} сек")

    async def start(self):
        """Запуск мгновенного сканирования всего рынка"""
        self.is_running = True

        # 1. Загружаем активные сигналы
        await self.signal_tracker.load_active_signals()

        # 2. Получаем ВСЕ пары рынка
        await self._load_all_market_symbols()

        # 3. Запускаем сканирование КАЖДОЙ пары в отдельной задаче
        logger.info(f"🎯 Запускаю сканирование {len(self.all_market_symbols)} пар...")
        for symbol in self.all_market_symbols:
            self._start_single_pair_scanner(symbol)

        # 4. Запускаем фоновые задачи
        background_tasks = []

        # Отслеживание активных сигналов (если нужно)
        if self.signal_tracker.active_signals:
            background_tasks.append(asyncio.create_task(
                self._tracking_loop(), name="signal_tracking"
            ))

        # Проверка подписок
        background_tasks.append(asyncio.create_task(
            self._subscription_check_loop(), name="subscription_check"
        ))

        # Обновление списка пар
        background_tasks.append(asyncio.create_task(
            self._continuous_symbols_updater(), name="symbols_updater"
        ))

        # Риск-менеджмент
        background_tasks.append(asyncio.create_task(
            self.risk_manager.start_daily_reset_scheduler(),
            name="risk_reset"
        ))

        try:
            await asyncio.gather(*background_tasks)
        except asyncio.CancelledError:
            logger.info("🛑 Сканер остановлен по запросу")
        finally:
            await self._shutdown()

    def _start_single_pair_scanner(self, symbol: str):
        """Запускает непрерывное сканирование одной пары"""
        if symbol in self.scanning_tasks:
            return

        task = asyncio.create_task(
            self._continuous_pair_scan(symbol),
            name=f"scan_{symbol.replace('/', '_')}"
        )
        self.scanning_tasks[symbol] = task

    async def _continuous_pair_scan(self, symbol: str):
        """Непрерывное сканирование одной пары"""
        logger.debug(f"🔍 Начинаю сканирование пары: {symbol}")

        while self.is_running:
            try:
                # Ограничиваем параллелизм
                async with self.semaphore:
                    # Анализируем пару
                    signal = await self.signal_analyzer.analyze_single_pair(symbol)

                    # Если найден сигнал - мгновенная отправка
                    if signal:
                        await self._process_signal_instantly(signal)

                # Пауза перед следующим сканированием этой пары
                await asyncio.sleep(self.scan_interval)

            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error(f"Ошибка сканирования {symbol}: {e}")
                await asyncio.sleep(10)  # Пауза при ошибке

    async def _process_signal_instantly(self, signal: TradeSignal):
        """Мгновенная обработка и отправка сигнала"""
        try:
            # 1. Добавляем в трекер
            await self.signal_tracker.add_signal(signal)

            # 2. МГНОВЕННО отправляем уведомление
            broadcast_result = await self.notification_service.broadcast_signal(signal)

            if broadcast_result['successful'] > 0:
                logger.info(f"⚡ Мгновенный сигнал {signal.symbol}: отправлено {broadcast_result['successful']} уведомлений")

        except Exception as e:
            logger.error(f"Ошибка обработки сигнала {signal.symbol}: {e}")

    async def _load_all_market_symbols(self):
        """Загружает ВСЕ пары рынка"""
        try:
            # Используем exchange_service для получения всех пар
            all_symbols = await self.signal_analyzer.exchange_service.get_all_symbols()

            # Фильтруем только USDT пары (если нужно)
            usdt_symbols = [s for s in all_symbols if s.endswith('/USDT')]

            self.all_market_symbols = set(usdt_symbols)
            logger.info(f"📊 Загружено {len(self.all_market_symbols)} пар рынка")

        except Exception as e:
            logger.error(f"Ошибка загрузки пар рынка: {e}")
            # Fallback: дефолтные пары
            self.all_market_symbols = set(self.app_config.default_symbols_list)

    async def _continuous_symbols_updater(self):
        """Постоянное обновление списка пар рынка"""
        logger.info("🔄 Запуск постоянного обновления списка пар")

        while self.is_running:
            try:
                await asyncio.sleep(self.symbols_update_interval)

                # Получаем актуальный список пар
                old_count = len(self.all_market_symbols)
                await self._load_all_market_symbols()
                new_count = len(self.all_market_symbols)

                # Находим новые пары
                if new_count > old_count:
                    # Получаем новые символы
                    updated_symbols = await self.signal_analyzer.exchange_service.get_all_symbols()
                    updated_set = set([s for s in updated_symbols if s.endswith('/USDT')])

                    new_symbols = updated_set - self.all_market_symbols
                    if new_symbols:
                        logger.info(f"🎉 Обнаружены новые пары: {len(new_symbols)}")

                        # Запускаем сканирование новых пар
                        for symbol in new_symbols:
                            self._start_single_pair_scanner(symbol)

                logger.debug(f"📈 Актуально пар: {len(self.all_market_symbols)}")

            except Exception as e:
                logger.error(f"Ошибка обновления списка пар: {e}")

    async def _tracking_loop(self):
        """Отслеживание активных сигналов"""
        logger.info("🎯 Запуск отслеживания сигналов")

        while self.is_running:
            try:
                if self.signal_tracker.active_signals:
                    await self.signal_tracker.monitor_signals()
                await asyncio.sleep(15)
            except Exception as e:
                logger.error(f"Ошибка отслеживания: {e}")
                await asyncio.sleep(10)

    async def _subscription_check_loop(self):
        """Проверка подписок"""
        logger.info("🔔 Запуск проверки подписок")

        while self.is_running:
            try:
                expired_users = await check_and_expire_subscriptions()
                if expired_users:
                    for user_id in expired_users:
                        try:
                            await self.bot.send_message(
                                user_id,
                                "⚠️ *Ваша PREMIUM подписка истекла*\n\n"
                                "Обновите подписку, чтобы продолжить получать сигналы.",
                                parse_mode="Markdown"
                            )
                        except Exception as e:
                            logger.debug(f"Не удалось уведомить {user_id}: {e}")
                await asyncio.sleep(3600)
            except Exception as e:
                logger.error(f"Ошибка проверки подписок: {e}")
                await asyncio.sleep(300)

    async def _shutdown(self):
        """Корректная остановка"""
        logger.info("🛑 Остановка сканера...")
        self.is_running = False

        # Отменяем все задачи сканирования
        for symbol, task in self.scanning_tasks.items():
            if not task.done():
                task.cancel()

        # Ожидаем завершения
        try:
            await asyncio.gather(*self.scanning_tasks.values(), return_exceptions=True)
        except Exception:
            pass

        # Останавливаем risk manager
        await self.risk_manager.stop_daily_reset_scheduler()

        # Закрываем соединение с биржей
        try:
            await self.exchange.close()
        except Exception as e:
            logger.error(f"Ошибка закрытия биржи: {e}")

        logger.info("✅ Сканер полностью остановлен")

    async def analyze_single_pair(self, symbol: str) -> Optional[TradeSignal]:
        """Анализ конкретной пары (для тестов)"""
        return await self.signal_analyzer.analyze_single_pair(symbol)

    def get_status(self) -> Dict[str, Any]:
        """Получить статус сканера"""
        return {
            'is_running': self.is_running,
            'active_scans': len(self.scanning_tasks),
            'total_symbols': len(self.all_market_symbols),
            'parallel_scans': self.max_parallel_scans,
            'scan_interval': self.scan_interval,
            'timestamp': datetime.now().isoformat()
        }