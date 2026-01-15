import re
import logging
from typing import Dict
from datetime import datetime

logger = logging.getLogger(__name__)


class EnhancedSignalFormatter:

    @staticmethod
    def escape_md(text) -> str:
        """Экранирование для MarkdownV2"""
        if text is None:
            return ""
        text = str(text)
        escape_chars = r'_*[]()~`>#+-=|{}.!'
        return re.sub(f'([{re.escape(escape_chars)}])', r'\\\1', text)

    @staticmethod
    def format_signal_html(signal: dict) -> str:
        """Форматирование сигнала в HTML для красивых сообщений"""

        # Эмодзи для направления
        side_emoji = "🟢" if signal.get('side') == 'BUY' else "🔴"
        side_text = "LONG" if signal.get('side') == 'BUY' else "SHORT"

        # Эмодзи для качества
        quality = signal.get('quality_rating', 'MEDIUM')
        quality_emojis = {
            'ULTRA': '🔥🔥🔥🔥',
            'STRONG': '🔥🔥🔥',
            'HIGH': '🔥🔥',
            'MEDIUM': '🔥',
            'LOW': '⚠️',
            'WEAK': '🚫'
        }
        quality_emoji = quality_emojis.get(quality, '🔥')

        # Расчет процентов
        entry = signal.get('entry', 0)
        tp1 = signal.get('tp1', 0)
        sl = signal.get('sl', 0)

        if entry and tp1 and sl:
            tp_percent = ((tp1 - entry) / entry * 100) if entry != 0 else 0
            sl_percent = ((sl - entry) / entry * 100) if entry != 0 else 0
            risk_reward = abs(tp_percent / sl_percent) if sl_percent != 0 else 0
        else:
            tp_percent = sl_percent = risk_reward = 0

        html = f"""
    <b>{quality_emoji} {quality} SIGNAL {quality_emoji}</b>

    <b>┏━━━━━━━━━━━━━━━━━━━</b>
    <b>┣ Pair:</b> <code>{signal.get('symbol', 'N/A')}</code>
    <b>┣ Direction:</b> {side_emoji} {side_text}
    <b>┣ Confidence:</b> {signal.get('confidence', 0) * 100:.1f}%
    <b>┣ Quality:</b> {signal.get('quality_score', 0):.1f}%

    <b>┣━━━━━━━━━━━━━━━━━━━</b>
    <b>┣ Entry:</b> <code>{entry:.4f}</code>
    <b>┣ TP1:</b> <code>{tp1:.4f}</code> <i>({tp_percent:+.2f}%)</i>
    <b>┣ SL:</b> <code>{sl:.4f}</code> <i>({sl_percent:+.2f}%)</i>
    <b>┣ R:R Ratio:</b> 1:{risk_reward:.2f}

    <b>┣━━━━━━━━━━━━━━━━━━━</b>
    <b>┣ Timeframes:</b>
    """

        # Добавляем анализ таймфреймов
        if 'timeframe_analysis' in signal and isinstance(signal['timeframe_analysis'], dict):
            for tf, analysis in signal['timeframe_analysis'].items():
                if analysis.get('signal') != 'none':
                    tf_signal = analysis.get('signal', 'none')
                    strength = analysis.get('strength', 0)
                    tf_emoji = "✅" if tf_signal == signal.get('side') else "⚠️"
                    html += f"<b>┣  {tf_emoji} {tf}:</b> {tf_signal} ({strength:.2f})\n"

        # Добавляем рекомендацию
        if 'quality_report' in signal and 'recommendation' in signal['quality_report']:
            html += f"\n<b>┣ Recommendation:</b>\n<b>┣ </b>{signal['quality_report']['recommendation']}\n"

        # Время сигнала
        timestamp = signal.get('timestamp', datetime.now())
        if isinstance(timestamp, str):
            time_str = timestamp
        elif hasattr(timestamp, 'strftime'):
            time_str = timestamp.strftime('%H:%M:%S')
        else:
            time_str = str(timestamp)

        html += f"""
    <b>┣━━━━━━━━━━━━━━━━━━━</b>
    <b>┣ Generated:</b> {time_str}
    <b>┗━━━━━━━━━━━━━━━━━━━</b>

    #CryptoPulse #{signal.get('symbol', '').replace('/', '').replace('-', '')}
    """

        return html

    @staticmethod
    def format_signal_markdown_v2(signal: dict) -> str:
        """Форматирование для MarkdownV2 (лучшая поддержка в Telegram)"""

        # Экранирование специальных символов
        def escape_md(text):
            if text is None:
                return ""
            text = str(text)
            for char in ['_', '*', '[', ']', '(', ')', '~', '`', '>', '#', '+', '-', '=', '|', '{', '}', '.', '!']:
                text = text.replace(char, f'\\{char}')
            return text

        side_emoji = "🟢" if signal.get('side') == 'BUY' else "🔴"
        side_text = "LONG" if signal.get('side') == 'BUY' else "SHORT"

        # Форматируем числа
        entry = signal.get('entry', 0)
        tp1 = signal.get('tp1', 0)
        sl = signal.get('sl', 0)

        message = f"""
    *{escape_md(signal.get('quality_rating', 'SIGNAL'))} SIGNAL*

    *Pair:* `{escape_md(signal.get('symbol', 'N/A'))}`
    *Direction:* {side_emoji} *{escape_md(side_text)}*
    *Confidence:* {escape_md(signal.get('confidence', 0) * 100):.1f}%
    *Quality Score:* {escape_md(signal.get('quality_score', 0)):.1f}%

    *Entry Price:* `{escape_md(entry):.4f}`
    *Take Profit 1:* `{escape_md(tp1):.4f}`
    *Stop Loss:* `{escape_md(sl):.4f}`

    *Timeframe Analysis:*
    """

        # Добавляем таймфреймы
        if 'timeframe_analysis' in signal and isinstance(signal['timeframe_analysis'], dict):
            for tf, analysis in signal['timeframe_analysis'].items():
                if analysis.get('signal') != 'none':
                    tf_signal = escape_md(analysis.get('signal', 'none'))
                    strength = analysis.get('strength', 0)
                    message += f"  • *{escape_md(tf)}:* {tf_signal} (strength: {strength:.2f})\n"

        message += f"\n*Generated:* {escape_md(datetime.now().strftime('%H:%M:%S UTC'))}"

        return message

    @staticmethod
    def format_signal_with_rating(signal_data: Dict) -> str:
        """Форматирует сигнал с расширенной информацией о качестве"""
        try:
            # Безопасное извлечение данных
            symbol = signal_data.get('symbol', 'N/A')
            signal_type = signal_data.get('signal_type', 'NONE')
            confidence = signal_data.get('confidence', 0) or 0
            entry_price = signal_data.get('entry_price', 0) or 0
            stop_loss = signal_data.get('stop_loss', 0) or 0
            take_profit_1 = signal_data.get('take_profit_1', 0) or 0
            take_profit_2 = signal_data.get('take_profit_2', 0) or 0
            timestamp = signal_data.get('timestamp')

            quality = signal_data.get('quality_report', {})
            if isinstance(quality, str):
                try:
                    import json
                    quality = json.loads(quality)
                except:
                    quality = {}

            # Эмодзи для силы сигнала
            strength_emojis = {
                'ULTRA': '🔥🔥🔥🔥',
                'STRONG': '🔥🔥🔥',
                'HIGH': '🔥🔥',
                'MEDIUM': '🔥',
                'LOW': '⚠️',
                'WEAK': '🚫'
            }

            strength = 'WEAK'
            strength_name = 'WEAK'

            if isinstance(quality, dict):
                strength = quality.get('strength', 'WEAK')
                strength_name = quality.get('strength_name', 'WEAK')

            emoji = strength_emojis.get(strength, '')

            # Расчет процентов
            risk_percent = 0
            reward_percent_1 = 0

            if entry_price and entry_price != 0:
                if stop_loss:
                    risk_percent = abs(entry_price - stop_loss) / entry_price * 100
                if take_profit_1:
                    reward_percent_1 = abs(take_profit_1 - entry_price) / entry_price * 100

            message = f"""
{emoji} *{strength_name} SIGNAL* {emoji}

*Пара:* `{symbol}`
*Направление:* {'🟢 LONG' if signal_type == 'BUY' else '🔴 SHORT'}
*Уверенность:* {confidence * 100:.1f}%

*Цена входа:* `{entry_price:.8f}`
*Stop Loss:* `{stop_loss:.8f}` ({risk_percent:.2f}%)
*Take Profit 1:* `{take_profit_1:.8f}` ({reward_percent_1:.2f}%)
*Take Profit 2:* `{take_profit_2:.8f}`

*Качество сигнала:* {quality.get('percentage', 0) if isinstance(quality, dict) else 0:.1f}%
*Рекомендация:* {quality.get('recommendation', 'N/A') if isinstance(quality, dict) else 'N/A'}

*Multi-Timeframe анализ:*
"""

            # Добавляем информацию по каждому ТФ
            timeframe_analysis = signal_data.get('timeframe_analysis', {})
            if isinstance(timeframe_analysis, dict):
                for tf, analysis in timeframe_analysis.items():
                    if isinstance(analysis, dict) and analysis.get('signal') != 'none':
                        signal = analysis.get('signal', 'none')
                        strength_val = analysis.get('strength', 0)
                        message += f"  • {tf}: {signal} (сила: {strength_val:.2f})\n"

            message += f"\n*Ключевые факторы:*\n"

            # Добавляем топ-3 фактора качества
            if isinstance(quality, dict) and 'factors' in quality:
                factors = quality['factors']
                if isinstance(factors, dict):
                    sorted_factors = sorted(
                        factors.items(),
                        key=lambda x: x[1].get('score', 0) if isinstance(x[1], dict) else 0,
                        reverse=True
                    )[:3]

                    for name, data in sorted_factors:
                        if isinstance(data, dict):
                            score = data.get('score', 0)
                            max_score = data.get('max', 1)
                            details = ""
                            if isinstance(data.get('details'), dict):
                                details = data['details'].get('reason', '')
                            message += f"  • {name}: {score}/{max_score} - {details}\n"

            # Форматирование времени
            if isinstance(timestamp, datetime):
                time_str = timestamp.strftime('%Y-%m-%d %H:%M:%S UTC')
            elif timestamp:
                time_str = str(timestamp)[:19] + ' UTC'
            else:
                time_str = "N/A"

            message += f"\n_Сгенерировано: {time_str}_"

            return message

        except Exception as e:
            logger.error(f"Ошибка форматирования сигнала: {e}")
            # Fallback сообщение
            return f"""
📊 *СИГНАЛ НАЙДЕН*

*Пара:* `{signal_data.get('symbol', 'N/A')}`
*Направление:* {'🟢 LONG' if signal_data.get('signal_type') == 'BUY' else '🔴 SHORT'}
*Цена входа:* `{signal_data.get('entry_price', 0):.8f}`
*Stop Loss:* `{signal_data.get('stop_loss', 0):.8f}`
*Take Profit:* `{signal_data.get('take_profit_1', 0):.8f}`

_Система оценки качества временно недоступна_
"""

    @staticmethod
    def calculate_percentage(entry: float, target: float) -> float:
        """Расчет процента изменения относительно точки входа."""
        if not entry or entry == 0:
            return 0.0
        return ((target - entry) / entry) * 100