import logging
import sys
import os
from logging.handlers import RotatingFileHandler
from datetime import datetime, timezone
import json

class ColorFormatter(logging.Formatter):
    """Форматтер с цветами для консоли"""

    # ANSI коды цветов
    COLORS = {
        'DEBUG': '\033[36m',  # Cyan
        'INFO': '\033[32m',  # Green
        'WARNING': '\033[33m',  # Yellow
        'ERROR': '\033[31m',  # Red
        'CRITICAL': '\033[41m',  # Red background
        'RESET': '\033[0m'  # Reset
    }

    def format(self, record):
        # Сохраняем оригинальный уровень
        original_levelname = record.levelname

        # Добавляем цвет к уровню
        if record.levelname in self.COLORS:
            colored_levelname = f"{self.COLORS[record.levelname]}{record.levelname:8}{self.COLORS['RESET']}"
            record.levelname = colored_levelname

        # Форматируем сообщение
        formatted_message = super().format(record)

        # Восстанавливаем оригинальный уровень
        record.levelname = original_levelname

        return formatted_message


class JSONFormatter(logging.Formatter):
    """Форматтер для структурированных JSON логов в файл"""

    def format(self, record):
        log_record = {
            'timestamp': datetime.now(timezone.utc).isoformat().replace('+00:00', 'Z'),
            'level': record.levelname,
            'logger': record.name,
            'message': record.getMessage(),
            'module': record.module,
            'function': record.funcName,
            'line': record.lineno
        }

        if record.exc_info:
            log_record['exception'] = self.formatException(record.exc_info)

        if hasattr(record, 'extra'):
            log_record.update(record.extra)

        return json.dumps(log_record, ensure_ascii=False)


def setup_logging():
    """Настройка системы логирования для всего приложения"""

    # Создаем папку для логов
    os.makedirs('logs', exist_ok=True)

    # Получаем корневой логгер
    root_logger = logging.getLogger()
    root_logger.setLevel(logging.INFO)

    # УДАЛЯЕМ ВСЕ СУЩЕСТВУЮЩИЕ ОБРАБОТЧИКИ
    # Это важно, чтобы не было дублирования
    for handler in root_logger.handlers[:]:
        root_logger.removeHandler(handler)

    # ========== КОНСОЛЬНЫЙ ОБРАБОТЧИК (цветной) ==========
    console_handler = logging.StreamHandler(sys.stdout)

    # Проверяем, поддерживает ли терминал цвета
    if sys.platform != "win32" or 'WT_SESSION' in os.environ:
        # Linux/Mac или Windows Terminal - поддерживает цвета
        console_formatter = ColorFormatter(
            '%(asctime)s | %(name)-25s | %(levelname)s | %(message)s',
            datefmt='%H:%M:%S'
        )
    else:
        # Старый Windows CMD - без цветов
        console_formatter = logging.Formatter(
            '%(asctime)s | %(name)-25s | %(levelname)-8s | %(message)s',
            datefmt='%H:%M:%S'
        )

    console_handler.setFormatter(console_formatter)
    console_handler.setLevel(logging.INFO)
    root_logger.addHandler(console_handler)

    # ========== ФАЙЛОВЫЙ ОБРАБОТЧИК (JSON) ==========
    try:
        file_handler = RotatingFileHandler(
            'logs/bot.json.log',
            maxBytes=10 * 1024 * 1024,  # 10MB
            backupCount=5,
            encoding='utf-8'
        )
        file_handler.setFormatter(JSONFormatter())
        file_handler.setLevel(logging.DEBUG)  # В файл пишем больше информации
        root_logger.addHandler(file_handler)
    except Exception as e:
        print(f"⚠️ Не удалось настроить файловый логгер: {e}")

    # ========== ФАЙЛОВЫЙ ОБРАБОТЧИК ДЛЯ ОШИБОК ==========
    try:
        error_handler = RotatingFileHandler(
            'logs/errors.log',
            maxBytes=5 * 1024 * 1024,  # 5MB
            backupCount=3,
            encoding='utf-8'
        )
        error_formatter = logging.Formatter(
            '%(asctime)s - %(name)s - %(levelname)s - %(message)s\n%(pathname)s:%(lineno)d\n',
            datefmt='%Y-%m-%d %H:%M:%S'
        )
        error_handler.setFormatter(error_formatter)
        error_handler.setLevel(logging.WARNING)  # Только WARNING и выше
        root_logger.addHandler(error_handler)
    except Exception as e:
        print(f"⚠️ Не удалось настроить обработчик ошибок: {e}")

    # ========== НАСТРАИВАЕМ УРОВНИ ДЛЯ КОНКРЕТНЫХ ЛОГГЕРОВ ==========

    # aiogram - только предупреждения и ошибки
    logging.getLogger('aiogram').setLevel(logging.WARNING)
    logging.getLogger('aiogram.event').setLevel(logging.WARNING)
    logging.getLogger('aiogram.dispatcher').setLevel(logging.WARNING)

    # asyncio - только ошибки
    logging.getLogger('asyncio').setLevel(logging.WARNING)

    # ccxt - только предупреждения
    logging.getLogger('ccxt').setLevel(logging.WARNING)

    # sqlalchemy - только ошибки
    logging.getLogger('sqlalchemy').setLevel(logging.WARNING)
    logging.getLogger('sqlalchemy.engine').setLevel(logging.WARNING)

    # aiosqlite - только ошибки
    logging.getLogger('aiosqlite').setLevel(logging.WARNING)

    # httpx - только ошибки
    logging.getLogger('httpx').setLevel(logging.WARNING)

    # Наши модули - DEBUG для отладки
    logging.getLogger('crypto_pulse').setLevel(logging.DEBUG)
    logging.getLogger('core').setLevel(logging.DEBUG)
    logging.getLogger('analytics').setLevel(logging.DEBUG)
    logging.getLogger('services').setLevel(logging.DEBUG)

    # Отключаем propagate для некоторых логгеров
    logging.getLogger('aiogram').propagate = False

    return root_logger


def get_logger(name: str) -> logging.Logger:
    """Создать логгер с указанным именем"""
    return logging.getLogger(name)