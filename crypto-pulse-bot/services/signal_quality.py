"""
Улучшенная система оценки качества сигналов
"""
from datetime import datetime, timezone
from typing import Dict, Tuple
from enum import Enum
import numpy as np
import logging

logger = logging.getLogger(__name__)


class SignalStrength(Enum):
    WEAK = 0
    LOW = 1
    MEDIUM = 2
    HIGH = 3
    STRONG = 4
    ULTRA = 5

    @property
    def display_name(self):
        return self.name

    @classmethod
    def from_score(cls, score: float) -> 'SignalStrength':
        """Конвертирует балл в уровень"""
        if score >= 4.5:
            return cls.ULTRA
        elif score >= 4.0:
            return cls.STRONG
        elif score >= 3.0:
            return cls.HIGH
        elif score >= 2.0:
            return cls.MEDIUM
        elif score >= 1.0:
            return cls.LOW
        else:
            return cls.WEAK


def _create_default_rating() -> Dict:
    """Создает дефолтный рейтинг"""
    return {
        'strength': SignalStrength.WEAK,
        'strength_name': 'WEAK',
        'score': 0.0,
        'max_score': 12.0,
        'percentage': 0.0,
        'factors': {},
        'recommendation': 'Ошибка оценки',
        'timestamp': datetime.now(timezone.utc)
    }


def _calculate_risk_reward_score(signal_data: Dict) -> float:
    """Оценивает соотношение риск/вознаграждение"""
    entry = signal_data.get('entry_price', 0)
    sl = signal_data.get('stop_loss', 0)
    tp = signal_data.get('take_profit_1', 0)

    if entry == 0 or sl == 0 or tp == 0:
        return 0.0

    risk = abs(entry - sl)
    reward = abs(tp - entry)

    if risk == 0:
        return 0.0

    rr_ratio = reward / risk

    if rr_ratio >= 2.0:
        return 1.5
    elif rr_ratio >= 1.5:
        return 1.2
    elif rr_ratio >= 1.0:
        return 1.0
    else:
        return 0.5


def _calculate_volume_score(signal_data: Dict) -> float:
    """Оценивает подтверждение объемом"""
    volume = signal_data.get('volume_24h', 0)
    if volume > 10000000:  # Высокий объем (>10M)
        return 1.5
    elif volume > 1000000:  # Средний объем (>1M)
        return 1.0
    else:
        return 0.5


def _calculate_trend_score(signal_data: Dict, mtf_analysis: Dict) -> float:
    """Оценивает выравнивание тренда"""
    signal_type = signal_data.get('signal_type', '')
    if not signal_type or not mtf_analysis:
        return 0.0

    trend_direction = 'bullish' if signal_type == 'BUY' else 'bearish'
    matching_trends = 0

    for tf, analysis in mtf_analysis.items():
        trend = analysis.get('trend', '')
        if trend == trend_direction:
            matching_trends += 1

    total_tfs = len(mtf_analysis)
    if total_tfs == 0:
        return 0.0

    ratio = matching_trends / total_tfs

    if ratio >= 0.8:  # 80%+ совпадение
        return 2.0
    elif ratio >= 0.6:
        return 1.5
    elif ratio >= 0.4:
        return 1.0
    else:
        return 0.0


def _calculate_mtf_score(mtf_analysis: Dict) -> float:
    """Рассчитывает балл MTF консенсуса"""
    if not mtf_analysis:
        return 0.0

    signals = []
    for tf, analysis in mtf_analysis.items():
        if analysis.get('signal') != 'none':
            signals.append(analysis['signal'])

    if not signals:
        return 0.0

    # Все ТФ согласны
    if len(set(signals)) == 1:
        return 2.0
    # Большинство согласны
    elif signals.count('BUY') > len(signals) / 2 or signals.count('SELL') > len(signals) / 2:
        return 1.5
    else:
        return 0.5


def _get_recommendation(strength: SignalStrength) -> str:
    """Генерирует рекомендацию"""
    recommendations = {
        SignalStrength.ULTRA: "🔥 СИЛЬНЫЙ СИГНАЛ - Высокая вероятность успеха",
        SignalStrength.STRONG: "✅ ХОРОШИЙ СИГНАЛ - Рекомендуется к входу",
        SignalStrength.HIGH: "👍 НАДЕЖНЫЙ СИГНАЛ - Можно рассматривать",
        SignalStrength.MEDIUM: "⚠️ УМЕРЕННЫЙ СИГНАЛ - Требует подтверждения",
        SignalStrength.LOW: "📉 СЛАБЫЙ СИГНАЛ - Рискованно",
        SignalStrength.WEAK: "🚫 ОЧЕНЬ СЛАБЫЙ - Не рекомендуется"
    }
    return recommendations.get(strength, "Нет данных")


def _calculate_rsi_score(signal_data: Dict) -> float:
    """Оценивает уровень RSI"""
    rsi = signal_data.get('rsi', 50)
    signal_type = signal_data.get('signal_type', '')

    if signal_type == 'BUY':
        if rsi < 30:
            return 1.0
        elif rsi < 35:
            return 0.8
        else:
            return 0.3
    elif signal_type == 'SELL':
        if rsi > 70:
            return 1.0
        elif rsi > 65:
            return 0.8
        else:
            return 0.3
    return 0.0


class EnhancedSignalQualityRater:
    """Улучшенный оценщик качества сигналов"""

    def __init__(self, config):
        self.config = config
        self.quality_weights = {
            'mtf_consensus': 2.0,
            'trend_alignment': 2.0,
            'volume_confirmation': 1.5,
            'rsi_level': 1.0,
            'risk_reward': 1.5,
            'volatility': 1.0,
            'divergence': 1.0,
            'support_resistance': 1.0,
            'market_hours': 0.5,
            'pattern_score': 1.5
        }

    def rate_signal(self, signal_data: Dict, mtf_analysis: Dict = None) -> Dict:
        """Оценивает качество сигнала"""
        try:
            factors = {}
            total_score = 0.0
            max_score = sum(self.quality_weights.values())

            # 1. MTF консенсус
            mtf_score = _calculate_mtf_score(mtf_analysis)
            factors['mtf_consensus'] = {
                'score': mtf_score,
                'max': 2.0,
                'details': f"MTF score: {mtf_score:.2f}"
            }
            total_score += mtf_score

            # 2. Выравнивание тренда
            trend_score = _calculate_trend_score(signal_data, mtf_analysis)
            factors['trend_alignment'] = {
                'score': trend_score,
                'max': 2.0,
                'details': f"Trend alignment: {trend_score:.2f}"
            }
            total_score += trend_score

            # 3. Подтверждение объемом
            volume_score = _calculate_volume_score(signal_data)
            factors['volume_confirmation'] = {
                'score': volume_score,
                'max': 1.5,
                'details': f"Volume confirmation: {volume_score:.2f}"
            }
            total_score += volume_score

            # 4. Уровень RSI
            rsi_score = _calculate_rsi_score(signal_data)
            factors['rsi_level'] = {
                'score': rsi_score,
                'max': 1.0,
                'details': f"RSI score: {rsi_score:.2f}"
            }
            total_score += rsi_score

            # 5. Риск/Вознаграждение
            rr_score = _calculate_risk_reward_score(signal_data)
            factors['risk_reward'] = {
                'score': rr_score,
                'max': 1.5,
                'details': f"R/R score: {rr_score:.2f}"
            }
            total_score += rr_score

            # 6. Баллы паттернов
            pattern_score = signal_data.get('pattern_score', 0.0)
            factors['pattern_score'] = {
                'score': pattern_score,
                'max': 1.5,
                'details': f"Patterns: {pattern_score:.2f}"
            }
            total_score += pattern_score

            # 7. Волатильность
            atr = signal_data.get('atr', 0)
            price = signal_data.get('entry_price', 1)
            if atr and price:
                atr_percent = (atr / price) * 100
                volatility_score = 1.0 if 1.0 <= atr_percent <= 3.0 else 0.5
                factors['volatility'] = {
                    'score': volatility_score,
                    'max': 1.0,
                    'details': f"ATR: {atr_percent:.2f}%"
                }
                total_score += volatility_score

            # Итоговый рейтинг
            final_score = min(total_score, max_score)
            percentage = (final_score / max_score) * 100 if max_score > 0 else 0
            strength = SignalStrength.from_score(percentage / 20)  # Конвертируем в 0-5

            return {
                'strength': strength,
                'strength_name': strength.display_name,
                'score': final_score,
                'max_score': max_score,
                'percentage': percentage,
                'factors': factors,
                'recommendation': _get_recommendation(strength),
                'timestamp': datetime.now(timezone.utc)
            }

        except Exception as e:
            logger.error(f"Ошибка оценки качества: {e}")
            return _create_default_rating()

