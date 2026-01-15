import config_override
import asyncio
import logging
import multiprocessing
import sys
import traceback
from aiogram import Bot, Dispatcher
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import BotCommand
from config import get_config
from handlers import user_handlers, admin_handlers
from core.market_worker import MarketWorker
from database import init_db, async_session, User
from sqlalchemy import select
import ccxt.async_support as ccxt
from middlewares.ban_check import BanCheckMiddleware
from logging_config import setup_logging

try:
    from utils.log_helper import log_startup_info, setup_module_loggers

    HAS_LOG_HELPER = True
except ImportError:
    HAS_LOG_HELPER = False
    print("⚠️ Модуль utils.log_helper не найден")


# Настройка команд в меню
async def set_main_menu(bot: Bot):
    commands = [
        BotCommand(command='/start', description='Перезапустить бота'),
        BotCommand(command='/menu', description='Главное меню'),
        BotCommand(command='/signals', description='Активные сигналы'),
        BotCommand(command='/settings', description='Настройки'),
        BotCommand(command='/help', description='Помощь')
    ]
    await bot.set_my_commands(commands)


async def main():
    # 0. Загружаем конфиг ПЕРВЫМ делом
    config = get_config()

    # 1. Настройка логирования
    setup_logging()

    # Инициализируем логгер
    logger = logging.getLogger(__name__)

    # Логируем информацию о запуске
    if HAS_LOG_HELPER:
        log_startup_info()
        setup_module_loggers()
    else:
        logger.info("🚀 Инициализация Crypto Pulse Bot...")

    logger.info("🚀 Инициализация Crypto Pulse Bot...")
    background_tasks = []

    # 2. Проверяем обязательные параметры конфига
    if not config.BOT_TOKEN:
        logger.error("❌ BOT_TOKEN не найден в конфигурации")
        return

    if not config.BYBIT_API_KEY or not config.BYBIT_API_SECRET:
        logger.error("❌ BYBIT_API_KEY или BYBIT_API_SECRET не найдены")
        return

    # 3. Инициализация базы данных
    try:
        await init_db()
        logger.info("✅ База данных инициализирована")
    except Exception as ex:
        logger.error(f"❌ Ошибка инициализации БД: {ex}")
        return

    # 4. Создание бота и диспетчера
    bot = Bot(token=config.BOT_TOKEN)  # ← Используем config
    dp = Dispatcher(storage=MemoryStorage())

    # Регистрация middleware
    dp.message.middleware(BanCheckMiddleware())

    # 5. Создание подключения к бирже
    try:
        exchange = ccxt.bybit({
            'enableRateLimit': True,
            'apiKey': config.BYBIT_API_KEY,  # ← Используем config
            'secret': config.BYBIT_API_SECRET,  # ← Используем config
            'options': {
                'defaultType': 'spot',
                'adjustForTimeDifference': True,
                'recvWindow': 10000,
            },
        })
        logger.info("✅ Подключение к ByBit установлено")
    except Exception as exc:
        logger.error(f"❌ Ошибка подключения к бирже: {exc}")
        await bot.session.close()
        return

    # 6. Проверка PREMIUM пользователей перед запуском
    async with async_session() as session:
        result = await session.execute(
            select(User).where(User.status == "PREMIUM")
        )
        premium_users = result.scalars().all()
        logger.info(f"👥 Найдено PREMIUM пользователей: {len(premium_users)}")

        if not premium_users:
            logger.warning("⚠️ НЕТ PREMIUM пользователей! Бот будет анализировать только дефолтные пары.")
            logger.info("💡 Добавьте PREMIUM пользователей через /admin или тестового юзера")
        else:
            # Лог пар, за которыми следят (первые 3)
            for user in premium_users[:3]:
                pairs = user.selected_pairs or "не заданы"
                logger.info(f"   👤 {user.user_id}: {pairs}")

    # 7. Инициализация воркера анализа рынка (передаем конфиг!)
    try:
        worker = MarketWorker(bot, exchange, config)  # ← Добавили config
        logger.info("✅ MarketWorker инициализирован")
    except Exception as ec:
        logger.error(f"❌ Ошибка инициализации MarketWorker: {ec}")
        await exchange.close()
        await bot.session.close()
        return

    # 8. Регистрация роутеров
    dp.include_router(admin_handlers.router)
    dp.include_router(user_handlers.router)

    # 9. Установка команд
    try:
        await set_main_menu(bot)
        logger.info("✅ Команды бота установлены")
    except Exception as ez:
        logger.warning(f"⚠️ Не удалось установить команды: {ez}")

    # 10. Запуск MarketWorker (ОСНОВНОЙ цикл анализа)
    async def run_worker():
        """Запуск основного воркера анализа"""
        try:
            logger.info("🚀 Запуск основного MarketWorker...")
            await worker.start()  # ✅ Запускаем ВСТРОЕННЫЙ цикл MarketWorker
        except asyncio.CancelledError:
            logger.info("🛑 MarketWorker остановлен")
        except Exception as worker_error:
            logger.error(f"❌ Ошибка в MarketWorker: {worker_error}")

    # Создаем и запускаем фоновую задачу
    worker_task = asyncio.create_task(run_worker(), name="market_worker")
    background_tasks.append(worker_task)  # ✅ Теперь работает

    logger.info("🚀 Бот запущен и готов к работе!")
    from health_check import health_monitor
    health_task = health_monitor.start_monitoring(interval_seconds=300)  # Каждые 5 минут
    background_tasks.append(health_task)
    logger.info("📊 MarketWorker запущен в фоновом режиме")

    try:
        # 11. Запуск поллинга Telegram
        await dp.start_polling(bot)
    except (KeyboardInterrupt, SystemExit):
        logger.info("🛑 Получен сигнал остановки...")
    finally:
        # Корректное завершение
        logger.info("🛑 Останавливаем компоненты бота...")

        # Отменяем фоновые задачи
        for task in background_tasks:
            if not task.done():
                task.cancel()
                try:
                    await asyncio.wait_for(task, timeout=3.0)
                except (asyncio.CancelledError, asyncio.TimeoutError):
                    pass

        # Закрываем соединения
        logger.info("🔌 Закрываем соединение с биржей...")
        try:
            await exchange.close()
        except Exception as eb:
            logger.error(f"⚠️ Ошибка при закрытии биржи: {eb}")

        logger.info("🔌 Закрываем сессию бота...")
        await bot.session.close()

        logger.info("✅ Бот полностью остановлен")


if __name__ == "__main__":
    # Исправляет ошибку TelegramConflictError при мультипроцессинге
    multiprocessing.freeze_support()

    try:
        asyncio.run(main())
    except (KeyboardInterrupt, SystemExit):
        # Получаем логгер для вывода
        logger = logging.getLogger(__name__)
        logger.info("🛑 Бот остановлен пользователем")
        sys.exit(0)  # Нормальный выход с кодом 0
    except Exception as e:
        logger = logging.getLogger(__name__)
        logger.critical(f"❌ Критическая ошибка при запуске: {e}", exc_info=True)
        traceback.print_exc()
        sys.exit(1)  # Выход с кодом ошибки 1