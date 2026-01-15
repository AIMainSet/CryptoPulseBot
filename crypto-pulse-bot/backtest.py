"""
backtest_complete.py - Полноценный бэктест с комиссиями, управлением капиталом,
множественными парами и сохранением в БД
"""
import asyncio
import logging
import pandas as pd
import numpy as np
from datetime import datetime
from typing import Dict, List, Optional, Any
import sys
import os
from tqdm import tqdm
import json

sys.path.append(os.path.dirname(os.path.abspath(__file__)))

from models.trade_signal import TradeSignal, SignalType
from core.advanced_signal_generator import AdvancedSignalGenerator
from database import async_session, init_db
from sqlalchemy import text
import ccxt.async_support as ccxt

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


class HistoricalDataManager:
    """Менеджер исторических данных с кэшированием"""

    def __init__(self, cache_dir: str = "./historical_cache"):
        self.cache_dir = cache_dir
        os.makedirs(cache_dir, exist_ok=True)
        self.exchange = ccxt.binance({'enableRateLimit': True})

    def _get_cache_path(self, symbol: str, timeframe: str, start_date: datetime, end_date: datetime) -> str:
        """Генерирует путь к кэшированным данным"""
        start_str = start_date.strftime("%Y%m%d")
        end_str = end_date.strftime("%Y%m%d")
        filename = f"{symbol.replace('/', '_')}_{timeframe}_{start_str}_{end_str}.parquet"
        return os.path.join(self.cache_dir, filename)

    async def load_data(self, symbol: str, timeframe: str,
                        start_date: datetime, end_date: datetime) -> pd.DataFrame:
        """Загружает данные из кэша или с биржи"""
        cache_path = self._get_cache_path(symbol, timeframe, start_date, end_date)

        # Пробуем загрузить из кэша
        if os.path.exists(cache_path):
            logger.info(f"Загружаем {symbol} {timeframe} из кэша...")
            try:
                df = pd.read_parquet(cache_path)
                # Проверяем, что данные покрывают нужный период
                if len(df) > 0:
                    df_first = df['timestamp'].iloc[0].to_pydatetime()
                    df_last = df['timestamp'].iloc[-1].to_pydatetime()
                    if df_first <= start_date and df_last >= end_date:
                        return df
            except Exception as e:
                logger.warning(f"Ошибка чтения кэша: {e}")

        # Загружаем с биржи
        logger.info(f"Загружаем {symbol} {timeframe} с биржи...")
        df = await self._fetch_from_exchange(symbol, timeframe, start_date, end_date)

        # Сохраняем в кэш
        if len(df) > 0:
            try:
                df.to_parquet(cache_path, index=False)
                logger.info(f"Данные сохранены в кэш: {cache_path}")
            except Exception as e:
                logger.error(f"Ошибка сохранения кэша: {e}")

        return df

    async def _fetch_from_exchange(self, symbol: str, timeframe: str,
                                   start_date: datetime, end_date: datetime) -> pd.DataFrame:
        """Загружает данные с биржи"""
        all_ohlcv = []
        since = int(start_date.timestamp() * 1000)
        until = int(end_date.timestamp() * 1000)

        while since < until:
            try:
                # Получаем порцию данных
                ohlcv = await self.exchange.fetch_ohlcv(
                    symbol, timeframe, since=since, limit=1000
                )

                if not ohlcv:
                    break

                all_ohlcv.extend(ohlcv)

                # Обновляем since для следующего запроса
                new_since = ohlcv[-1][0] + 1
                if new_since <= since:
                    break  # Защита от бесконечного цикла
                since = new_since

                # Пауза для соблюдения лимитов
                await asyncio.sleep(0.1)

            except Exception as e:
                logger.error(f"Ошибка загрузки данных: {e}")
                break

        # Создаем DataFrame
        if not all_ohlcv:
            return pd.DataFrame()

        df = pd.DataFrame(
            all_ohlcv,
            columns=['timestamp', 'open', 'high', 'low', 'close', 'volume']
        )
        df['timestamp'] = pd.to_datetime(df['timestamp'], unit='ms')

        # Фильтруем по датам
        mask = (df['timestamp'] >= start_date) & (df['timestamp'] <= end_date)
        df = df[mask].reset_index(drop=True)

        # Конвертируем типы
        numeric_cols = ['open', 'high', 'low', 'close', 'volume']
        df[numeric_cols] = df[numeric_cols].apply(pd.to_numeric, errors='coerce')

        logger.info(f"Загружено {len(df)} свечей для {symbol} {timeframe}")
        return df

    async def close(self):
        """Закрывает соединения"""
        await self.exchange.close()


class VirtualExchange:
    """Виртуальная биржа для бэктеста"""

    def __init__(self, data_dict: Dict[str, pd.DataFrame], symbol: str, commission: float = 0.001):
        """
        data_dict: {таймфрейм: DataFrame} для всех используемых ТФ
        commission: комиссия в долях (0.001 = 0.1%)
        """
        self.data_dict = data_dict
        self.symbol = symbol
        self.commission = commission

        # Инициализируем индексы
        self.indices = {tf: 0 for tf in data_dict.keys()}

        # Проверяем, что все DataFrame имеют одинаковую длину
        self.validate_data()

        # Текущая цена (из основного ТФ 1h)
        self.current_price = None
        self.current_time = None

    def validate_data(self):
        """Проверяет целостность данных"""
        if not self.data_dict:
            raise ValueError("Нет данных для инициализации виртуальной биржи")

        # Основной таймфрейм должен быть 1h
        if '1h' not in self.data_dict:
            raise ValueError("Отсутствует основной таймфрейм 1h")

    async def fetch_ohlcv(self, symbol: str, timeframe: str, limit: int = 250, since: Optional[int] = None):
        """Имитация получения OHLCV данных"""
        if symbol != self.symbol:
            raise ValueError(f"Символ {symbol} не соответствует {self.symbol}")

        if timeframe not in self.data_dict:
            raise ValueError(f"Таймфрейм {timeframe} не доступен")

        df = self.data_dict[timeframe]
        current_idx = self.indices[timeframe]

        # Определяем начальный индекс
        if since is not None:
            # Конвертируем since в datetime
            since_dt = pd.to_datetime(since, unit='ms')
            # Находим индекс
            timestamps = df['timestamp']
            mask = timestamps >= since_dt
            if mask.any():
                start_idx = max(0, mask.idxmax() - 1)
            else:
                start_idx = max(0, current_idx - limit)
        else:
            start_idx = max(0, current_idx - limit)

        end_idx = current_idx
        data_slice = df.iloc[start_idx:end_idx]

        # Преобразуем в формат CCXT
        ohlcv_list = []
        for _, row in data_slice.iterrows():
            timestamp_ms = int(row['timestamp'].timestamp() * 1000)
            ohlcv_list.append([
                timestamp_ms,
                float(row['open']),
                float(row['high']),
                float(row['low']),
                float(row['close']),
                float(row['volume'])
            ])

        return ohlcv_list

    async def fetch_ticker(self, symbol: str):
        """Имитация получения текущего тикера"""
        if symbol != self.symbol:
            raise ValueError(f"Символ {symbol} не соответствует {self.symbol}")

        df = self.data_dict['1h']
        current_idx = self.indices['1h']

        if current_idx >= len(df):
            return None

        current_row = df.iloc[current_idx]

        # Обновляем текущие значения
        self.current_price = float(current_row['close'])
        self.current_time = current_row['timestamp']

        return {
            'last': self.current_price,
            'bid': self.current_price * (1 - self.commission),
            'ask': self.current_price * (1 + self.commission),
            'baseVolume': float(current_row['volume']),
            'quoteVolume': float(current_row['volume']) * self.current_price
        }

    def advance(self, steps: int = 1):
        """Перемещает время вперед"""
        for tf in self.data_dict.keys():
            self.indices[tf] = min(self.indices[tf] + steps, len(self.data_dict[tf]) - 1)

    def set_time(self, idx: int):
        """Устанавливает конкретное время"""
        for tf in self.data_dict.keys():
            self.indices[tf] = min(idx, len(self.data_dict[tf]) - 1)

    def get_current_datetime(self):
        """Возвращает текущее время"""
        return self.current_time

    async def close(self):
        pass


class BacktestResult:
    """Класс для хранения результатов бэктеста"""

    def __init__(self, symbol: str, config: Dict):
        self.symbol = symbol
        self.config = config
        self.trades: List[Dict] = []
        self.equity_curve: List[float] = []
        self.daily_returns: List[float] = []
        self.metrics: Dict[str, Any] = {}

    def add_trade(self, trade: Dict):
        """Добавляет сделку"""
        self.trades.append(trade)

    def calculate_metrics(self, initial_balance: float):
        """Рассчитывает метрики производительности"""
        if not self.trades:
            return

        # Основные метрики
        total_trades = len(self.trades)
        winning_trades = [t for t in self.trades if t['profit_pct'] > 0]
        losing_trades = [t for t in self.trades if t['profit_pct'] <= 0]

        # Win Rate
        win_rate = len(winning_trades) / total_trades * 100 if total_trades > 0 else 0

        # Прибыль/убыток
        total_profit_pct = sum(t['profit_pct'] for t in self.trades)
        total_profit_usd = sum(t['profit_usd'] for t in self.trades)

        # Средние значения
        avg_win = np.mean([t['profit_pct'] for t in winning_trades]) if winning_trades else 0
        avg_loss = np.mean([t['profit_pct'] for t in losing_trades]) if losing_trades else 0

        # Profit Factor
        gross_profit = sum(max(t['profit_usd'], 0) for t in self.trades)
        gross_loss = abs(sum(min(t['profit_usd'], 0) for t in self.trades))
        profit_factor = gross_profit / gross_loss if gross_loss > 0 else float('inf')

        # Максимальная просадка
        if self.equity_curve:
            max_drawdown = 0
            peak = self.equity_curve[0]
            for value in self.equity_curve:
                if value > peak:
                    peak = value
                drawdown = (peak - value) / peak * 100
                if drawdown > max_drawdown:
                    max_drawdown = drawdown
        else:
            max_drawdown = 0

        # Sharpe Ratio (упрощенный)
        if self.daily_returns:
            returns_array = np.array(self.daily_returns)
            sharpe_ratio = np.mean(returns_array) / np.std(returns_array) * np.sqrt(365) if np.std(
                returns_array) > 0 else 0
        else:
            sharpe_ratio = 0

        self.metrics = {
            'total_trades': total_trades,
            'winning_trades': len(winning_trades),
            'losing_trades': len(losing_trades),
            'win_rate': win_rate,
            'total_profit_pct': total_profit_pct,
            'total_profit_usd': total_profit_usd,
            'avg_win_pct': avg_win,
            'avg_loss_pct': avg_loss,
            'profit_factor': profit_factor,
            'max_drawdown_pct': max_drawdown,
            'sharpe_ratio': sharpe_ratio,
            'final_balance': initial_balance + total_profit_usd if self.equity_curve else initial_balance
        }


class CompleteBacktestEngine:
    """Полноценный движок бэктеста"""

    def __init__(self, config: Dict = None):
        self.config = config or {
            'initial_balance': 10000.0,
            'risk_per_trade': 1.0,  # 1% риска на сделку
            'commission': 0.001,  # 0.1% комиссия
            'min_trade_quality': 'MEDIUM',  # Минимальное качество сигнала
            'max_open_positions': 1,  # Макс открытых позиций
            'use_stop_loss': True,
            'use_take_profit': True,
            'enable_trailing_stop': False,
            'trailing_stop_activation': 0.5,  # Активация на 0.5% прибыли
            'trailing_stop_distance': 0.3  # Дистанция 0.3%
        }

        self.data_manager = HistoricalDataManager()
        self.results: Dict[str, BacktestResult] = {}

    async def backtest_symbol(self, symbol: str, start_date: datetime,
                              end_date: datetime) -> Optional[BacktestResult]:
        """Выполняет бэктест для одной пары"""
        logger.info(f"\n{'=' * 60}")
        logger.info(f"🚀 Запуск бэктеста для {symbol}")
        logger.info(f"Период: {start_date.date()} - {end_date.date()}")
        logger.info(f"{'=' * 60}")

        # Загружаем данные для всех необходимых таймфреймов
        timeframes = ['15m', '1h', '4h']  # Таймфреймы для анализа
        data_dict = {}

        for tf in timeframes:
            df = await self.data_manager.load_data(symbol, tf, start_date, end_date)
            if len(df) < 100:  # Минимум 100 свечей
                logger.error(f"Недостаточно данных для {symbol} {tf}: {len(df)} свечей")
                return None
            data_dict[tf] = df

        # Создаем виртуальную биржу
        exchange = VirtualExchange(data_dict, symbol, self.config['commission'])

        # Создаем генератор сигналов
        generator = AdvancedSignalGenerator(exchange, [symbol])

        # Инициализируем результат
        result = BacktestResult(symbol, self.config.copy())
        result.equity_curve.append(self.config['initial_balance'])

        # Состояние бэктеста
        balance = self.config['initial_balance']
        positions = []  # Текущие позиции
        daily_balance = {}  # Баланс по дням

        # Основной цикл бэктеста
        df_1h = data_dict['1h']
        total_bars = len(df_1h)

        # Начинаем с достаточного отступа для индикаторов
        start_idx = 300

        # Инициализируем переменные для закрытия позиций в конце
        current_price = 0.0
        current_time = datetime.now()

        # Прогресс-бар
        pbar = tqdm(total=total_bars - start_idx, desc=f"Бэктест {symbol}")

        for idx in range(start_idx, total_bars):
            # Устанавливаем текущее время
            exchange.set_time(idx)
            ticker = await exchange.fetch_ticker(symbol)

            if not ticker:
                pbar.update(1)
                continue

            current_time = exchange.get_current_datetime()
            current_price = ticker['last']

            # Обновляем баланс по дням (для расчета Sharpe Ratio)
            current_day = current_time.date()
            if current_day not in daily_balance:
                daily_balance[current_day] = balance

            # 1. Проверяем закрытие позиций
            positions_to_close = []

            for pos_idx, position in enumerate(positions):
                close_price = None
                close_reason = None

                # Проверяем стоп-лосс
                if position['side'] == 'BUY' and current_price <= position['sl']:
                    close_price = position['sl']
                    close_reason = 'SL'
                elif position['side'] == 'SELL' and current_price >= position['sl']:
                    close_price = position['sl']
                    close_reason = 'SL'

                # Проверяем тейк-профит
                if not close_reason and position['tp1']:
                    if position['side'] == 'BUY' and current_price >= position['tp1']:
                        close_price = position['tp1']
                        close_reason = 'TP1'
                    elif position['side'] == 'SELL' and current_price <= position['tp1']:
                        close_price = position['tp1']
                        close_reason = 'TP1'

                # Проверяем трейлинг-стоп
                if not close_reason and self.config['enable_trailing_stop']:
                    if position.get('trailing_active', False):
                        if position['side'] == 'BUY' and current_price <= position['trailing_stop']:
                            close_price = position['trailing_stop']
                            close_reason = 'TRAILING_SL'
                        elif position['side'] == 'SELL' and current_price >= position['trailing_stop']:
                            close_price = position['trailing_stop']
                            close_reason = 'TRAILING_SL'

                    # Активируем трейлинг-стоп при достижении порога прибыли
                    elif position['entry_price']:
                        profit_pct = abs(current_price - position['entry_price']) / position['entry_price'] * 100
                        if profit_pct >= self.config['trailing_stop_activation']:
                            position['trailing_active'] = True
                            if position['side'] == 'BUY':
                                position['trailing_stop'] = current_price * (
                                            1 - self.config['trailing_stop_distance'] / 100)
                            else:
                                position['trailing_stop'] = current_price * (
                                            1 + self.config['trailing_stop_distance'] / 100)

                # Закрываем позицию, если нужно
                if close_reason and close_price:
                    # Рассчитываем результат
                    entry_price = position['entry_price']
                    position_size = position['position_size']

                    if position['side'] == 'BUY':
                        profit_pct = ((close_price - entry_price) / entry_price) * 100
                    else:
                        profit_pct = ((entry_price - close_price) / entry_price) * 100

                    # Учитываем комиссии (на открытие и закрытие)
                    commission_total = position_size * entry_price * self.config['commission'] + \
                                       position_size * close_price * self.config['commission']

                    profit_usd = (profit_pct / 100) * position_size - commission_total

                    # Обновляем баланс
                    balance += profit_usd

                    # Сохраняем сделку
                    trade = {
                        'symbol': symbol,
                        'side': position['side'],
                        'entry_time': position['entry_time'],
                        'entry_price': entry_price,
                        'exit_time': current_time,
                        'exit_price': close_price,
                        'position_size': position_size,
                        'profit_pct': profit_pct,
                        'profit_usd': profit_usd,
                        'commission': commission_total,
                        'result': close_reason,
                        'quality': position.get('signal_quality', 'UNKNOWN')
                    }

                    result.add_trade(trade)
                    result.equity_curve.append(balance)

                    # Обновляем дневной баланс
                    daily_balance[current_day] = balance

                    positions_to_close.append(pos_idx)

                    # Логируем закрытие
                    logger.debug(f"[{current_time.strftime('%Y-%m-%d %H:%M')}] "
                                 f"Закрыта позиция {symbol} {position['side']}: "
                                 f"{profit_pct:+.2f}% ({close_reason})")

            # Удаляем закрытые позиции (в обратном порядке)
            for pos_idx in sorted(positions_to_close, reverse=True):
                positions.pop(pos_idx)

            # 2. Если можно открывать новые позиции, ищем сигналы
            if len(positions) < self.config['max_open_positions']:
                try:
                    signal_dict = await generator.analyze_pair(symbol)

                    if signal_dict:
                        # Преобразуем в TradeSignal
                        signal = TradeSignal(
                            symbol=symbol,
                            side=SignalType(signal_dict['signal_type']),
                            entry=signal_dict['entry_price'],
                            sl=signal_dict['stop_loss'],
                            tp1=signal_dict.get('take_profit_1'),
                            tp2=signal_dict.get('take_profit_2'),
                            timestamp=signal_dict['timestamp'],
                            confidence=signal_dict.get('confidence', 0.0),
                            quality_rating=signal_dict.get('quality_rating'),
                            quality_score=signal_dict.get('quality_score'),
                            quality_report=signal_dict.get('quality_report')
                        )

                        # Фильтруем по качеству
                        quality_map = {'WEAK': 0, 'LOW': 1, 'MEDIUM': 2, 'HIGH': 3, 'STRONG': 4, 'ULTRA': 5}
                        signal_quality_level = quality_map.get(signal.quality_rating, 0)
                        min_quality_level = quality_map.get(self.config['min_trade_quality'], 2)

                        if signal_quality_level >= min_quality_level:
                            # Рассчитываем размер позиции
                            risk_amount = balance * (self.config['risk_per_trade'] / 100)
                            risk_per_unit = abs(signal.entry - signal.sl)

                            if risk_per_unit > 0:
                                position_size = risk_amount / risk_per_unit

                                # Учитываем комиссию на открытие
                                position_size *= (1 - self.config['commission'])

                                # Открываем позицию
                                position = {
                                    'symbol': symbol,
                                    'side': signal.side.value,
                                    'entry_time': current_time,
                                    'entry_price': signal.entry,
                                    'sl': signal.sl,
                                    'tp1': signal.tp1,
                                    'tp2': signal.tp2,
                                    'position_size': position_size,
                                    'signal_quality': signal.quality_rating,
                                    'trailing_active': False,
                                    'trailing_stop': None
                                }

                                positions.append(position)

                                logger.info(f"[{current_time.strftime('%Y-%m-%d %H:%M')}] "
                                            f"Открыта позиция {symbol} {signal.side.value} "
                                            f"по {signal.entry:.2f}, TP: {signal.tp1:.2f}, "
                                            f"SL: {signal.sl:.2f}, Качество: {signal.quality_rating}")

                except Exception as e:
                    logger.error(f"Ошибка анализа {symbol}: {e}")

            # Обновляем прогресс
            pbar.update(1)

        # Закрываем прогресс-бар
        pbar.close()

        # Закрываем оставшиеся позиции по последней цене
        for position in positions:
            # Используем сохраненные значения current_price и current_time
            close_price = current_price
            entry_price = position['entry_price']
            position_size = position['position_size']

            if position['side'] == 'BUY':
                profit_pct = ((close_price - entry_price) / entry_price) * 100
            else:
                profit_pct = ((entry_price - close_price) / entry_price) * 100

            commission_total = position_size * entry_price * self.config['commission'] + \
                               position_size * close_price * self.config['commission']

            profit_usd = (profit_pct / 100) * position_size - commission_total
            balance += profit_usd

            trade = {
                'symbol': symbol,
                'side': position['side'],
                'entry_time': position['entry_time'],
                'entry_price': entry_price,
                'exit_time': current_time,
                'exit_price': close_price,
                'position_size': position_size,
                'profit_pct': profit_pct,
                'profit_usd': profit_usd,
                'commission': commission_total,
                'result': 'END_OF_PERIOD',
                'quality': position.get('signal_quality', 'UNKNOWN')
            }

            result.add_trade(trade)
            result.equity_curve.append(balance)

        # Рассчитываем дневную доходность для Sharpe Ratio
        daily_balances = sorted(daily_balance.items())
        for i in range(1, len(daily_balances)):
            prev_balance = daily_balances[i - 1][1]
            curr_balance = daily_balances[i][1]
            if prev_balance > 0:
                daily_return = (curr_balance - prev_balance) / prev_balance * 100
                result.daily_returns.append(daily_return)

        # Рассчитываем метрики
        result.calculate_metrics(self.config['initial_balance'])

        # Сохраняем результаты в БД
        await self.save_results_to_db(symbol, result)

        return result

    @staticmethod
    async def save_results_to_db(symbol: str, result: BacktestResult):
        """Сохраняет результаты бэктеста в БД"""
        try:
            async with async_session() as session:
                # Очищаем старые записи для этого символа
                await session.execute(
                    text("DELETE FROM backtest_results WHERE symbol = :symbol"),
                    {'symbol': symbol}
                )

                # Сохраняем метрики
                for metric_name, metric_value in result.metrics.items():
                    await session.execute(
                        text("""
                            INSERT INTO backtest_results 
                            (symbol, metric_name, metric_value, test_date) 
                            VALUES (:symbol, :metric_name, :metric_value, :test_date)
                        """),
                        {
                            'symbol': symbol,
                            'metric_name': metric_name,
                            'metric_value': float(metric_value) if isinstance(metric_value, (int, float)) else str(
                                metric_value),
                            'test_date': datetime.now()
                        }
                    )

                await session.commit()
                logger.info(f"Результаты бэктеста для {symbol} сохранены в БД")

        except Exception as e:
            logger.error(f"Ошибка сохранения результатов в БД: {e}")

    async def run_multi_symbol(self, symbols: List[str], start_date: datetime,
                               end_date: datetime) -> Dict[str, BacktestResult]:
        """Запускает бэктест для нескольких пар"""
        logger.info(f"\n{'#' * 60}")
        logger.info(f"🧪 МНОГОПАРНЫЙ БЭКТЕСТ")
        logger.info(f"Период: {start_date.date()} - {end_date.date()}")
        logger.info(f"Пары: {', '.join(symbols)}")
        logger.info(f"{'#' * 60}\n")

        all_results = {}

        # Запускаем бэктест для каждой пары
        for symbol in symbols:
            try:
                result = await self.backtest_symbol(symbol, start_date, end_date)
                if result:
                    all_results[symbol] = result

                    # Выводим краткие результаты
                    metrics = result.metrics
                    logger.info(f"\n📊 Результаты {symbol}:")
                    logger.info(f"   Сделок: {metrics['total_trades']}")
                    logger.info(f"   Win Rate: {metrics['win_rate']:.1f}%")
                    logger.info(f"   Profit Factor: {metrics['profit_factor']:.2f}")
                    logger.info(f"   Общая прибыль: {metrics['total_profit_pct']:.1f}%")
                    logger.info(f"   Макс. просадка: {metrics['max_drawdown_pct']:.1f}%")

            except Exception as e:
                logger.error(f"Ошибка бэктеста для {symbol}: {e}")

        # Агрегированные результаты
        if all_results:
            self.generate_aggregate_report(all_results)

        return all_results

    @staticmethod
    def generate_aggregate_report(results: Dict[str, BacktestResult]):
        """Генерирует агрегированный отчет"""
        logger.info(f"\n{'#' * 60}")
        logger.info(f"📈 АГРЕГИРОВАННЫЙ ОТЧЕТ")
        logger.info(f"{'#' * 60}")

        # Рассчитываем агрегированные метрики
        total_trades = sum(r.metrics['total_trades'] for r in results.values())
        total_profit = sum(r.metrics['total_profit_pct'] for r in results.values())
        avg_win_rate = np.mean([r.metrics['win_rate'] for r in results.values()])
        avg_profit_factor = np.mean([r.metrics['profit_factor'] for r in results.values()])
        max_drawdown = max([r.metrics['max_drawdown_pct'] for r in results.values()])

        logger.info(f"Всего пар: {len(results)}")
        logger.info(f"Всего сделок: {total_trades}")
        logger.info(f"Средний Win Rate: {avg_win_rate:.1f}%")
        logger.info(f"Средний Profit Factor: {avg_profit_factor:.2f}")
        logger.info(f"Общая прибыль: {total_profit:.1f}%")
        logger.info(f"Худшая просадка: {max_drawdown:.1f}%")

        # Рекомендации
        logger.info(f"\n💡 РЕКОМЕНДАЦИИ:")

        if avg_win_rate < 45:
            logger.info("⚠️  Низкий Win Rate. Увеличьте MIN_SCORE в генераторе")
        elif avg_win_rate > 65:
            logger.info("✅ Отличный Win Rate!")

        if avg_profit_factor < 1.3:
            logger.info("⚠️  Низкий Profit Factor. Проверьте соотношение риск/прибыль")
        else:
            logger.info(f"✅ Profit Factor хороший: {avg_profit_factor:.2f}")

        if max_drawdown > 20:
            logger.info(f"⚠️  Высокая просадка: {max_drawdown:.1f}%. Уменьшите риск на сделку")

        # Сохраняем отчет в файл
        CompleteBacktestEngine.save_report_to_file(results)

    @staticmethod
    def save_report_to_file(results: Dict[str, BacktestResult]):
        """Сохраняет отчет в файлы"""
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")

        # Сохраняем метрики
        metrics_data = {}
        for symbol, result in results.items():
            metrics_data[symbol] = result.metrics

        with open(f'backtest_metrics_{timestamp}.json', 'w') as f:
            json.dump(metrics_data, f, indent=2, default=str)

        # Сохраняем все сделки
        all_trades = []
        for symbol, result in results.items():
            for trade in result.trades:
                trade['symbol'] = symbol
                all_trades.append(trade)

        if all_trades:
            trades_df = pd.DataFrame(all_trades)
            trades_df.to_csv(f'backtest_trades_{timestamp}.csv', index=False)

        logger.info(f"\n📁 Отчеты сохранены:")
        logger.info(f"   - backtest_metrics_{timestamp}.json")
        logger.info(f"   - backtest_trades_{timestamp}.csv")

    async def optimize_parameters(self, symbols: List[str], start_date: datetime,
                                  end_date: datetime, param_grid: Dict):
        """Оптимизирует параметры стратегии"""
        logger.info(f"\n{'#' * 60}")
        logger.info(f"🔬 ОПТИМИЗАЦИЯ ПАРАМЕТРОВ")
        logger.info(f"{'#' * 60}")

        best_config = None
        best_score = -float('inf')
        results_history = []

        # Генерируем комбинации параметров
        param_combinations = self._generate_param_combinations(param_grid)

        logger.info(f"Всего комбинаций: {len(param_combinations)}")

        for i, params in enumerate(param_combinations, 1):
            logger.info(f"\n📊 Тест {i}/{len(param_combinations)}: {params}")

            # Обновляем конфигурацию
            self.config.update(params)

            # Запускаем бэктест
            try:
                results = await self.run_multi_symbol(symbols[:1], start_date, end_date)

                if results:
                    # Оцениваем результаты
                    symbol = symbols[0]
                    metrics = results[symbol].metrics

                    # Функция оценки (можно настроить)
                    score = (metrics['win_rate'] * 0.4 +
                             metrics['profit_factor'] * 0.4 +
                             (100 - metrics['max_drawdown_pct']) * 0.2)

                    results_history.append({
                        'params': params,
                        'score': score,
                        'metrics': metrics
                    })

                    logger.info(f"   Score: {score:.2f}, Win Rate: {metrics['win_rate']:.1f}%, "
                                f"Profit Factor: {metrics['profit_factor']:.2f}")

                    if score > best_score:
                        best_score = score
                        best_config = params.copy()
                        logger.info(f"   🎯 Новая лучшая конфигурация!")

            except Exception as e:
                logger.error(f"   Ошибка: {e}")

        # Выводим лучшую конфигурацию
        if best_config:
            logger.info(f"\n{'#' * 60}")
            logger.info(f"🏆 ЛУЧШАЯ КОНФИГУРАЦИЯ")
            logger.info(f"{'#' * 60}")
            for key, value in best_config.items():
                logger.info(f"   {key}: {value}")
            logger.info(f"   Score: {best_score:.2f}")

            # Сохраняем историю оптимизации
            with open('optimization_history.json', 'w') as f:
                json.dump(results_history, f, indent=2, default=str)

            return best_config

        return None

    @staticmethod
    def _generate_param_combinations(param_grid: Dict) -> List[Dict]:
        """Генерирует все комбинации параметров"""
        from itertools import product

        keys = param_grid.keys()
        values = param_grid.values()

        combinations = []
        for combination in product(*values):
            combinations.append(dict(zip(keys, combination)))

        return combinations

    async def close(self):
        """Закрывает ресурсы"""
        await self.data_manager.close()


async def main():
    """Главная функция"""

    # Инициализация БД
    await init_db()

    # Создаем таблицу для результатов бэктеста, если ее нет
    async with async_session() as session:
        await session.execute(text("""
            CREATE TABLE IF NOT EXISTS backtest_results (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                symbol TEXT NOT NULL,
                metric_name TEXT NOT NULL,
                metric_value TEXT NOT NULL,
                test_date DATETIME NOT NULL
            )
        """))
        await session.commit()

    # Конфигурация
    config = {
        'initial_balance': 10000.0,
        'risk_per_trade': 1.0,
        'commission': 0.001,
        'min_trade_quality': 'MEDIUM',
        'max_open_positions': 1,
        'use_stop_loss': True,
        'use_take_profit': True,
        'enable_trailing_stop': False,
        'trailing_stop_activation': 0.5,
        'trailing_stop_distance': 0.3
    }

    # Создаем движок
    engine = CompleteBacktestEngine(config)

    try:
        # Пример 1: Бэктест одной пары
        symbols = ["BTC/USDT"]
        start_date = datetime(2024, 1, 1)
        end_date = datetime(2024, 7, 1)  # 6 месяцев

        logger.info("Запуск бэктеста для BTC/USDT...")
        # Используем результат для отчета
        first_results = await engine.run_multi_symbol(symbols, start_date, end_date)

        # Пример 2: Оптимизация параметров
        param_grid = {
            'risk_per_trade': [0.5, 1.0, 1.5],
            'min_trade_quality': ['LOW', 'MEDIUM', 'HIGH'],
            'enable_trailing_stop': [True, False]
        }

        best_config = await engine.optimize_parameters(
            symbols, start_date, end_date, param_grid
        )

        if best_config:
            # Перезапускаем с лучшими параметрами
            engine.config.update(best_config)
            # Используем результат для отчета
            final_results = await engine.run_multi_symbol(symbols, start_date, end_date)

    except KeyboardInterrupt:
        logger.info("Бэктест прерван пользователем")
    except Exception as e:
        logger.error(f"Ошибка при запуске бэктеста: {e}")
        import traceback
        traceback.print_exc()
    finally:
        await engine.close()


if __name__ == "__main__":
    asyncio.run(main())