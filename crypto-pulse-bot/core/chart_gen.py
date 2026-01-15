# chart_gen.py - обновите функцию create_signal_chart
import mplfinance as mpf
import pandas as pd
import os
import logging
from datetime import datetime

logger = logging.getLogger(__name__)


def create_signal_chart(df: pd.DataFrame, signal: dict, chart_type: str = 'candle') -> str:
    """
    Создает профессиональный график для сигнала

    Args:
        df: DataFrame с OHLCV данными
        signal: dict с данными сигнала
        chart_type: 'candle' или 'line'
    """
    try:
        # Подготовка данных
        plot_df = df.copy()

        # Убедимся, что есть нужные колонки
        if 'timestamp' in plot_df.columns:
            plot_df['timestamp'] = pd.to_datetime(plot_df['timestamp'], unit='ms')
            plot_df.set_index('timestamp', inplace=True)

        # Ограничиваем количество свечей
        num_candles = min(len(plot_df), 100)
        plot_df = plot_df.iloc[-num_candles:]

        # Стиль графика
        mc = mpf.make_marketcolors(
            up='#26a69a', down='#ef5350',
            edge='inherit', wick='inherit',
            volume='#8b9dc3'
        )

        style = mpf.make_mpf_style(
            base_mpf_style='charles',
            marketcolors=mc,
            gridstyle='--',
            gridcolor='#2c3e50',
            facecolor='#1e272e',
            edgecolor='#2c3e50',
            figcolor='#1e272e',
            rc={'axes.labelcolor': 'white',
                'xtick.color': 'white',
                'ytick.color': 'white'}
        )

        # Создаем папку для графиков
        os.makedirs('charts', exist_ok=True)

        # Генерируем имя файла
        symbol_clean = signal['symbol'].replace('/', '_')
        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        file_path = f'charts/signal_{symbol_clean}_{timestamp}.png'

        # Подготовка дополнительных линий (вход, TP, SL)
        addplot = []
        hlines = {}

        # Линия входа
        if 'entry' in signal:
            entry_line = pd.Series(
                [signal['entry']] * len(plot_df),
                index=plot_df.index
            )
            addplot.append(mpf.make_addplot(
                entry_line,
                type='line',
                color='#f39c12',
                width=1.5,
                linestyle='--',
                label='Entry'
            ))

        # Take Profit
        if 'tp1' in signal:
            tp_line = pd.Series(
                [signal['tp1']] * len(plot_df),
                index=plot_df.index
            )
            addplot.append(mpf.make_addplot(
                tp_line,
                type='line',
                color='#2ecc71',
                width=1.5,
                linestyle='--',
                label='TP1'
            ))

        # Stop Loss
        if 'sl' in signal:
            sl_line = pd.Series(
                [signal['sl']] * len(plot_df),
                index=plot_df.index
            )
            addplot.append(mpf.make_addplot(
                sl_line,
                type='line',
                color='#e74c3c',
                width=1.5,
                linestyle='--',
                label='SL'
            ))

        # Настраиваем параметры графика
        plot_kwargs = {
            'type': chart_type,
            'style': style,
            'title': f"{signal['symbol']} - {signal['side']}",
            'ylabel': 'Price (USDT)',
            'ylabel_lower': 'Volume',
            'volume': True,
            'addplot': addplot,
            'savefig': file_path,
            'figratio': (16, 9),
            'figscale': 1.2,
            'tight_layout': True,
            'datetime_format': '%H:%M',
            'xrotation': 0
        }

        # Рисуем график
        mpf.plot(plot_df, **plot_kwargs)

        logger.info(f"✅ График создан: {file_path}")
        return file_path

    except Exception as e:
        logger.error(f"❌ Ошибка создания графика: {e}")
        return None