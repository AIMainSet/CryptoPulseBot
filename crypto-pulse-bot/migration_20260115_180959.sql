-- Миграция с SQLite на PostgreSQL
-- Создано: 2026-01-15 18:09:59.159146

-- Отключаем проверку внешних ключей на время миграции
SET session_replication_role = 'replica';


-- Таблица: users
DROP TABLE IF EXISTS users CASCADE;
CREATE TABLE users (
    id BIGINT NOT NULL PRIMARY KEY,
    user_id BIGINT NOT NULL,
    username TEXT NULL,
    status TEXT NOT NULL,
    subscribed_until TIMESTAMP WITH TIME ZONE NULL,
    selected_pairs TEXT NOT NULL,
    daily_risk_limit DOUBLE PRECISION NOT NULL,
    daily_risk_used DOUBLE PRECISION NOT NULL,
    max_open_positions BIGINT NOT NULL,
    risk_reset_time TIMESTAMP WITH TIME ZONE NULL,
    deposit DOUBLE PRECISION NOT NULL,
    risk_per_trade DOUBLE PRECISION NOT NULL,
    is_banned BOOLEAN NOT NULL
);

-- Данные для таблицы users
INSERT INTO users VALUES
(1, 924451210, 'woolfin', 'PREMIUM', '2026-01-28 17:47:51.249681', 'BTC/USDT,ETH/USDT,SOL/USDT,BNB/USDT,ADA/USDT,XRP/USDT,DOT/USDT', 5.0, 0.25415978816992557, 5, '2026-01-16 00:00:00.015300', 1000.0, 1.0, 0),
(2, 5107874013, 'miruet70', 'FREE', NULL, 'BTC/USDT,ETH/USDT', 2.0, 0.0, 5, '2026-01-16 00:00:00.015300', 1000.0, 1.0, 0),
(3, 7845113056, 'memcurse', 'FREE', NULL, 'BTC/USDT,ETH/USDT,BNB/USDT,SOL/USDT', 2.0, 0.0, 5, NULL, 1000.0, 1.0, 0);


-- Таблица: signals_history
DROP TABLE IF EXISTS signals_history CASCADE;
CREATE TABLE signals_history (
    id BIGINT NOT NULL PRIMARY KEY,
    symbol TEXT NOT NULL,
    side TEXT NOT NULL,
    entry_price DOUBLE PRECISION NOT NULL,
    tp1 DOUBLE PRECISION NULL,
    tp2 DOUBLE PRECISION NULL,
    tp3 DOUBLE PRECISION NULL,
    sl DOUBLE PRECISION NULL,
    exit_price DOUBLE PRECISION NULL,
    status TEXT NOT NULL,
    profit_pct DOUBLE PRECISION NULL,
    timestamp TIMESTAMP WITH TIME ZONE NOT NULL,
    user_id BIGINT NOT NULL
);

-- Данные для таблицы signals_history
INSERT INTO signals_history VALUES
(1, 'ETH/USDT', 'sell', 2933.54, 2809.65, 2913.69, 2910.25, 3057.43, 3129.69, 'SL', -6.686460726630628, '2025-12-30 02:06:56.376666', 0),
(2, 'XRP/USDT', 'sell', 1.849, 1.78, 1.8437, 1.8436, 1.918, 1.9897, 'SL', -7.609518658734454, '2025-12-30 02:06:59.162525', 0),
(3, 'BNB/USDT', 'buy', 853.9, 871.0, 871.7, 872.2, 837.5, 871.5, 'TP', 2.0611312800093717, '2025-12-30 02:07:00.254982', 0),
(4, 'BTC/USDT', 'sell', 87209.0, 83957.2, 87071.3, 86806.4, 90460.8, 90546.6, 'SL', -3.827127934043512, '2025-12-30 02:07:01.300993', 0),
(5, 'ADA/USDT', 'sell', 0.3527, 0.32080000000000003, 0.3517, 0.3504, 0.3846, 0.3879, 'SL', -9.980153104621493, '2025-12-30 02:07:02.331616', 0),
(6, 'SOL/USDT', 'sell', 123.28, 116.42000000000002, 122.6, 122.3, 130.14, 131.35, 'SL', -6.546073977936399, '2025-12-30 02:07:03.464621', 0),
(7, 'SOL/USDT', 'BUY', 135.3, 137.0, 138.69, NULL, 132.76, 139.55, 'TP', -3.1411677753141167, '2026-01-09 20:05:20.486140', 0);


-- Таблица: signal_statistics
DROP TABLE IF EXISTS signal_statistics CASCADE;
CREATE TABLE signal_statistics (
    id BIGINT NOT NULL PRIMARY KEY,
    signal_id TEXT NULL,
    symbol TEXT NULL,
    direction TEXT NULL,
    entry_price DOUBLE PRECISION NULL,
    stop_loss DOUBLE PRECISION NULL,
    take_profit_1 DOUBLE PRECISION NULL,
    take_profit_2 DOUBLE PRECISION NULL,
    take_profit_3 DOUBLE PRECISION NULL,
    quality_rating TEXT NULL,
    quality_score DOUBLE PRECISION NULL,
    generated_at TIMESTAMP WITH TIME ZONE NULL,
    result TEXT NULL,
    closed_at TIMESTAMP WITH TIME ZONE NULL,
    profit_loss_percent DOUBLE PRECISION NULL,
    mtf_consensus_score BIGINT NULL,
    trend_strength_score BIGINT NULL,
    volume_score BIGINT NULL,
    rsi_score BIGINT NULL,
    risk_reward_score BIGINT NULL
);


-- Таблица: backtest_results
DROP TABLE IF EXISTS backtest_results CASCADE;
CREATE TABLE backtest_results (
    id BIGINT NOT NULL PRIMARY KEY,
    symbol TEXT NOT NULL,
    metric_name TEXT NOT NULL,
    metric_value TEXT NOT NULL,
    test_date TIMESTAMP WITH TIME ZONE NOT NULL
);


-- Таблица: invoices
DROP TABLE IF EXISTS invoices CASCADE;
CREATE TABLE invoices (
    id BIGINT NOT NULL PRIMARY KEY,
    invoice_id TEXT NOT NULL,
    user_id BIGINT NOT NULL,
    amount DOUBLE PRECISION NOT NULL,
    asset TEXT NOT NULL,
    status TEXT NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL,
    paid_at TIMESTAMP WITH TIME ZONE NULL
);


-- Таблица: payments
DROP TABLE IF EXISTS payments CASCADE;
CREATE TABLE payments (
    id BIGINT NOT NULL PRIMARY KEY,
    user_id BIGINT NOT NULL,
    amount DOUBLE PRECISION NOT NULL,
    tariff TEXT NOT NULL,
    status TEXT NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL
);


-- Таблица: ml_market_snapshots
DROP TABLE IF EXISTS ml_market_snapshots CASCADE;
CREATE TABLE ml_market_snapshots (
    id BIGINT NOT NULL PRIMARY KEY,
    signal_id BIGINT NULL,
    symbol TEXT NOT NULL,
    timestamp TIMESTAMP WITH TIME ZONE NOT NULL,
    price DOUBLE PRECISION NOT NULL,
    rsi DOUBLE PRECISION NULL,
    macd DOUBLE PRECISION NULL,
    macd_signal DOUBLE PRECISION NULL,
    bollinger_upper DOUBLE PRECISION NULL,
    bollinger_lower DOUBLE PRECISION NULL,
    atr DOUBLE PRECISION NULL,
    volume DOUBLE PRECISION NULL,
    volume_ma_ratio DOUBLE PRECISION NULL,
    mtf_analysis JSONB NULL,
    outcome TEXT NULL,
    outcome_price DOUBLE PRECISION NULL,
    outcome_percentage DOUBLE PRECISION NULL,
    outcome_timestamp TIMESTAMP WITH TIME ZONE NULL
);


-- Включаем проверку внешних ключей
SET session_replication_role = 'origin';

-- Создаем индексы
CREATE INDEX IF NOT EXISTS idx_symbol_timestamp ON ml_market_snapshots (symbol, timestamp);
