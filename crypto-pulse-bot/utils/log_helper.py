"""
Вспомогательные функции для улучшенного логирования
"""
import logging
import sys
from typing import Optional


def setup_module_loggers():
    """Настройка логгеров для разных модулей"""

    # Форматтер для всех логгеров
    formatter = logging.Formatter(
        '%(asctime)s | %(name)-25s | %(levelname)-8s | %(message)s',
        datefmt='%H:%M:%S'
    )

    # Настройка логгеров для основных модулей
    modules = {
        '__main__': logging.INFO,
        'core.market_worker': logging.INFO,
        'core.signal_analyzer_service': logging.INFO,
        'core.notification_service': logging.INFO,
        'core.signal_tracker_service': logging.DEBUG,
        'analytics.unified_analyzer': logging.INFO,
        'analytics.multi_timeframe_analyzer': logging.INFO,
        'core.advanced_signal_generator': logging.INFO,
        'services.risk_manager': logging.INFO,
        'database': logging.WARNING,
        'handlers': logging.INFO
    }

    for module_name, level in modules.items():
        logger = logging.getLogger(module_name)
        logger.setLevel(level)

        # Добавляем обработчик если его нет
        if not logger.handlers:
            handler = logging.StreamHandler(sys.stdout)
            handler.setFormatter(formatter)
            logger.addHandler(handler)

        # Отключаем propagate чтобы избежать дублирования
        logger.propagate = False

    return modules


def log_startup_info():
    """Логирование информации о запуске"""
    import sys
    import platform
    import logging

    logger = logging.getLogger(__name__)

    startup_info = f"""
╔══════════════════════════════════════════╗
║        CRYPTO PULSE BOT STARTING         ║
╠══════════════════════════════════════════╣
║ Python: {platform.python_version():<30} ║
║ Platform: {platform.platform():<26} ║
║ Log Level: INFO{'':<26} ║
╚══════════════════════════════════════════╝
    """

    for line in startup_info.strip().split('\n'):
        logger.info(line)


def log_shutdown_info():
    """Логирование информации о завершении"""
    import logging
    from datetime import datetime

    logger = logging.getLogger(__name__)

    shutdown_info = f"""
╔══════════════════════════════════════════╗
║        CRYPTO PULSE BOT STOPPED          ║
╠══════════════════════════════════════════╣
║ Time: {datetime.now().strftime('%H:%M:%S'):<30} ║
║ Exit Code: 0{'':<27} ║
╚══════════════════════════════════════════╝
    """

    for line in shutdown_info.strip().split('\n'):
        logger.info(line)