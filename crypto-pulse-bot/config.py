import os
from typing import List, Optional
from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic import Field


class Config(BaseSettings):
    # Telegram
    BOT_TOKEN: str = Field(..., description="Токен бота Telegram")
    ADMIN_IDS: str = Field(default="", description="ID администраторов через запятую")

    # Bybit API
    BYBIT_API_KEY: str = Field(..., description="API ключ Bybit")
    BYBIT_API_SECRET: str = Field(..., description="Секрет Bybit")
    BYBIT_TESTNET: bool = Field(default=True, description="Использовать тестовую сеть")

    # CryptoBot (оплата)
    CRYPTOBOT_TOKEN: Optional[str] = Field(None, description="Токен CryptoBot")

    # Database
    DB_URL: str = Field(default="sqlite+aiosqlite:///./data/database.db", description="URL базы данных")

    # Risk Management
    DEFAULT_DAILY_RISK_LIMIT: float = Field(default=2.0, ge=0.1, le=10.0)
    DEFAULT_RISK_PER_TRADE: float = Field(default=1.0, ge=0.1, le=5.0)
    DEFAULT_MAX_POSITIONS: int = Field(default=5, ge=1, le=20)

    # Signal Quality
    MIN_SIGNAL_QUALITY: str = Field(default="MEDIUM", description="Минимальное качество сигнала")

    # Performance
    CACHE_TTL_OHLCV: int = Field(default=60, description="TTL кэша OHLCV в секундах")
    CACHE_TTL_INDICATORS: int = Field(default=120, description="TTL кэша индикаторов")
    PARALLEL_PAIRS: int = Field(default=10, ge=1, le=20, description="Параллельный анализ пар")
    REQUEST_DELAY: float = Field(default=0.1, description="Задержка между запросами API")

    # Logging
    LOG_LEVEL: str = Field(default="INFO")
    LOG_TO_FILE: bool = Field(default=True)

    # Monitoring
    SENTRY_DSN: Optional[str] = Field(None)

    # Default symbols
    DEFAULT_SYMBOLS: str = Field(
        default="BTC/USDT,ETH/USDT,BNB/USDT,SOL/USDT",
        description="Торговые пары через запятую"
    )

    # ========== ВОТ СЮДА ДОБАВЛЯЕМ НОВЫЕ НАСТРОЙКИ ДЛЯ MARKET WORKER ==========

    # Market Scanning
    SCAN_ENTIRE_MARKET: bool = Field(
        default=True,
        description="Сканировать весь рынок (True) или только пары премиум пользователей (False)"
    )
    MIN_VOLUME_USDT: float = Field(
        default=100000,
        description="Минимальный объем USDT для фильтрации пар"
    )
    MAX_MARKET_PAIRS: int = Field(
        default=200,
        ge=10,
        le=1000,
        description="Максимальное количество пар для анализа при сканировании всего рынка"
    )

    # Market Worker - общие настройки
    MARKET_ANALYSIS_INTERVAL: int = Field(
        default=60,
        ge=30,
        le=3600,
        description="Интервал анализа рынка в секундах"
    )
    MARKET_TRACKING_INTERVAL: int = Field(
        default=30,
        ge=10,
        le=300,
        description="Интервал отслеживания активных сигналов в секундах"
    )
    MAX_ANALYSIS_PAIRS: int = Field(
        default=100,
        ge=1,
        le=1000,
        description="Максимальное количество пар для одновременного анализа"
    )
    ENABLE_SIGNAL_NOTIFICATIONS: bool = Field(
        default=True,
        description="Включить отправку уведомлений о сигналах"
    )
    MAX_CONSECUTIVE_ERRORS: int = Field(
        default=5,
        ge=1,
        le=20,
        description="Максимальное количество последовательных ошибок перед паузой"
    )

    # Market Worker - кэширование
    SYMBOLS_CACHE_TTL: int = Field(
        default=300,
        description="TTL кэша списка символов в секундах (5 минут)"
    )
    PRICE_CACHE_TTL: int = Field(
        default=30,
        description="TTL кэша цен в секундах"
    )

    # Market Worker - лимиты
    NOTIFICATION_BATCH_SIZE: int = Field(
        default=20,
        ge=1,
        le=100,
        description="Размер батча для отправки уведомлений"
    )
    NOTIFICATION_BATCH_DELAY: float = Field(
        default=1.0,
        ge=0.1,
        le=5.0,
        description="Задержка между батчами уведомлений в секундах"
    )

    # Market Worker - дополнительные настройки
    ENABLE_SUBSCRIPTION_CHECKS: bool = Field(
        default=True,
        description="Включить проверку подписок"
    )
    SUBSCRIPTION_CHECK_INTERVAL: int = Field(
        default=3600,
        description="Интервал проверки подписок в секундах"
    )

    # Market Worker - отладка
    DEBUG_MARKET_WORKER: bool = Field(
        default=False,
        description="Включить режим отладки для Market Worker"
    )

    # ========== КОНЕЦ НОВЫХ НАСТРОЕК ==========

    @property
    def admin_ids_list(self) -> List[int]:
        if not self.ADMIN_IDS:
            return []
        return [int(x.strip()) for x in self.ADMIN_IDS.split(",") if x.strip()]

    @property
    def default_symbols_list(self) -> List[str]:
        if not self.DEFAULT_SYMBOLS:
            return ["BTC/USDT", "ETH/USDT", "BNB/USDT", "SOL/USDT"]
        return [s.strip().upper() for s in self.DEFAULT_SYMBOLS.split(",") if s.strip()]

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore"
    )


# Глобальная переменная для singleton
_config_instance: Optional[Config] = None
_config_initialized = False


def get_config() -> Config:
    """Ленивая загрузка конфига с выводом информации при первом создании"""
    global _config_instance, _config_initialized

    if _config_instance is None:
        try:
            _config_instance = Config()
            _log_config_info(_config_instance)
            _config_initialized = True
        except Exception as e:
            print(f"❌ Ошибка загрузки конфигурации: {e}")
            print("⚠️  Убедитесь, что файл .env существует и содержит все необходимые переменные")
            exit(1)

    return _config_instance


def _log_config_info(config: Config) -> None:
    """Логирует информацию о загруженном конфиге"""
    print(f"✅ Конфигурация загружена успешно")
    print(f"   ADMIN_IDS: {config.admin_ids_list}")
    print(f"   DEFAULT_SYMBOLS: {config.default_symbols_list}")

    # Market Worker конфиг
    print(f"\n📊 Market Worker Config:")
    print(f"   MARKET_ANALYSIS_INTERVAL: {config.MARKET_ANALYSIS_INTERVAL} сек")
    print(f"   MARKET_TRACKING_INTERVAL: {config.MARKET_TRACKING_INTERVAL} сек")
    print(f"   MAX_ANALYSIS_PAIRS: {config.MAX_ANALYSIS_PAIRS} пар")
    print(f"   ENABLE_SIGNAL_NOTIFICATIONS: {'✅ Включено' if config.ENABLE_SIGNAL_NOTIFICATIONS else '❌ Выключено'}")
    print(f"   MAX_CONSECUTIVE_ERRORS: {config.MAX_CONSECUTIVE_ERRORS}")
    print(f"   SCAN_ENTIRE_MARKET: {'✅ Да' if config.SCAN_ENTIRE_MARKET else '❌ Нет'}")
    print(f"   MIN_VOLUME_USDT: ${config.MIN_VOLUME_USDT:,.0f}")


def init_monitoring():
    """Инициализация мониторинга (Sentry)"""
    config = get_config()  # Получаем конфиг лениво
    if config.SENTRY_DSN:
        import sentry_sdk
        from sentry_sdk.integrations.asyncio import AsyncioIntegration
        from sentry_sdk.integrations.logging import LoggingIntegration

        sentry_sdk.init(
            dsn=config.SENTRY_DSN,
            integrations=[
                AsyncioIntegration(),
                LoggingIntegration(level=config.LOG_LEVEL)
            ],
            traces_sample_rate=1.0,
            environment="development" if config.BYBIT_TESTNET else "production",
        )
        print(f"✅ Sentry мониторинг инициализирован")