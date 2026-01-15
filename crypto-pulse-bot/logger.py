"""
Централизованная система логирования для всего проекта
"""
import logging
import sys
import os
from logging.handlers import RotatingFileHandler
from datetime import datetime
import json


class CustomFormatter(logging.Formatter):
    """Кастомный форматтер для консоли"""

    # Цвета для разных уровней
    COLORS = {
        'DEBUG': '\033[36m',  # Циан
        'INFO': '\033[32m',  # Зеленый
        'WARNING': '\033[33m',  # Желтый
        'ERROR': '\033[31m',  # Красный
        'CRITICAL': '\033[41m',  # Красный фон
        'RESET': '\033[0m'  # Сброс
    }

    def format(self, record):
        # Добавляем цвет
        if record.levelname in self.COLORS:
            levelname_color = f"{self.COLORS[record.levelname]}{record.levelname}{self.COLORS['RESET']}"
            record.levelname = levelname_color

        # Форматируем время
        record.asctime = datetime.now().strftime('%H:%M:%S')

        # Создаем сообщение
        message = f"{record.asctime} - {record.name} - {record.levelname} - {record.getMessage()}"

        # Добавляем информацию об исключении, если есть
        if record.exc_info:
            message += f"\n{self.formatException(record.exc_info)}"

        return message


def setup_logging(log_level: str = "INFO", log_to_file: bool = True):
    """
    Настройка системы логирования

    Args:
        log_level: Уровень логирования (DEBUG, INFO, WARNING, ERROR, CRITICAL)
        log_to_file: Сохранять ли логи в файл
    """

    # Создаем папку для логов
    os.makedirs('logs', exist_ok=True)

    # Получаем корневой логгер
    root_logger = logging.getLogger()

    # Устанавливаем уровень
    numeric_level = getattr(logging, log_level.upper(), None)
    if not isinstance(numeric_level, int):
        numeric_level = logging.INFO
    root_logger.setLevel(numeric_level)

    # Удаляем существующие обработчики
    for handler in root_logger.handlers[:]:
        root_logger.removeHandler(handler)

    # 1. Обработчик для консоли
    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.setFormatter(CustomFormatter())
    console_handler.setLevel(numeric_level)
    root_logger.addHandler(console_handler)

    if log_to_file:
        # 2. Обработчик для основного файла
        file_handler = RotatingFileHandler(
            'logs/app.log',
            maxBytes=10 * 1024 * 1024,  # 10MB
            backupCount=5,
            encoding='utf-8'
        )
        file_formatter = logging.Formatter(
            '%(asctime)s - %(name)s - %(levelname)s - %(message)s',
            datefmt='%Y-%m-%d %H:%M:%S'
        )
        file_handler.setFormatter(file_formatter)
        file_handler.setLevel(numeric_level)
        root_logger.addHandler(file_handler)

        # 3. Обработчик для ошибок (отдельный файл)
        error_handler = RotatingFileHandler(
            'logs/error.log',
            maxBytes=5 * 1024 * 1024,  # 5MB
            backupCount=3,
            encoding='utf-8'
        )
        error_handler.setFormatter(file_formatter)
        error_handler.setLevel(logging.WARNING)  # Только WARNING и выше
        root_logger.addHandler(error_handler)

    # Настраиваем уровни для сторонних библиотек
    logging.getLogger('aiogram').setLevel(logging.WARNING)
    logging.getLogger('asyncio').setLevel(logging.WARNING)
    logging.getLogger('ccxt').setLevel(logging.WARNING)
    logging.getLogger('sqlalchemy').setLevel(logging.WARNING)

    return root_logger


# Создаем глобальный логгер
logger = logging.getLogger(__name__)