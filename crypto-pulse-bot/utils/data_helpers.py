"""
Утилиты для работы с данными
"""
import pandas as pd
import pandas_ta as ta
from typing import List, Dict, Any
import numpy as np


def create_dataframe(ohlcv: List[List]) -> pd.DataFrame:
    """Создает DataFrame из OHLCV данных"""
    df = pd.DataFrame(
        ohlcv,
        columns=['timestamp', 'open', 'high', 'low', 'close', 'volume']
    )
    df['timestamp'] = pd.to_datetime(df['timestamp'], unit='ms')

    # Конвертируем типы
    numeric_cols = ['open', 'high', 'low', 'close', 'volume']
    df[numeric_cols] = df[numeric_cols].apply(pd.to_numeric, errors='coerce')

    return df


def calculate_indicators(df: pd.DataFrame) -> pd.DataFrame:
    """Рассчитывает стандартные индикаторы"""
    # EMA
    df['ema_20'] = ta.ema(df['close'], length=20)
    df['ema_50'] = ta.ema(df['close'], length=50)
    df['ema_200'] = ta.ema(df['close'], length=200)

    # RSI
    df['rsi'] = ta.rsi(df['close'], length=14)

    # ATR
    df['atr'] = ta.atr(df['high'], df['low'], df['close'], length=14)

    # MACD
    try:
        macd = ta.macd(df['close'], fast=12, slow=26, signal=9)
        if macd is not None:
            df = pd.concat([df, macd], axis=1)
    except Exception:
        pass

    # Volume SMA
    df['volume_sma_20'] = df['volume'].rolling(20).mean()

    # Fill NaN
    for col in df.columns:
        if col not in ['timestamp', 'open', 'high', 'low', 'close', 'volume']:
            df[col] = df[col].ffill()

    return df


def detect_divergence(df: pd.DataFrame, lookback: int = 10) -> Dict[str, Any]:
    """Обнаруживает дивергенции"""
    if len(df) < lookback * 2:
        return {}

    results = {}

    # RSI дивергенция
    if 'rsi' in df.columns:
        price_lows = df['low'].rolling(lookback, center=True).min()
        rsi_lows = df['rsi'].rolling(lookback, center=True).min()

        # Бычья дивергенция
        if price_lows.iloc[-1] < price_lows.iloc[-lookback] and \
                rsi_lows.iloc[-1] > rsi_lows.iloc[-lookback]:
            results['bullish_rsi_divergence'] = True

        # Медвежья дивергенция
        price_highs = df['high'].rolling(lookback, center=True).max()
        rsi_highs = df['rsi'].rolling(lookback, center=True).max()

        if price_highs.iloc[-1] > price_highs.iloc[-lookback] and \
                rsi_highs.iloc[-1] < rsi_highs.iloc[-lookback]:
            results['bearish_rsi_divergence'] = True

    return results


def calculate_risk_reward(entry: float, stop_loss: float, take_profit: float) -> Dict[str, float]:
    """Рассчитывает метрики риск/вознаграждение"""
    if entry == 0:
        return {}

    risk = abs(entry - stop_loss)
    reward = abs(take_profit - entry)

    if risk == 0:
        return {}

    return {
        'risk_reward_ratio': reward / risk,
        'risk_percent': (risk / entry) * 100,
        'reward_percent': (reward / entry) * 100
    }