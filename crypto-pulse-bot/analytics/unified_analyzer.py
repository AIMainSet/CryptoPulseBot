"""
Исправленный унифицированный анализатор
"""
import logging
from typing import Optional, Dict, Any
from datetime import datetime, timezone

from analytics.multi_timeframe_analyzer import MultiTimeframeAnalyzer
from services.signal_quality import EnhancedSignalQualityRater
from models.trade_signal import TradeSignal, SignalType
from utils.data_helpers import create_dataframe, calculate_risk_reward
from config import get_config

logger = logging.getLogger(__name__)


class UnifiedAnalyzer:
    "Улучшенный унифицированный анализатор"
    def __init__(self, exchange, config=None):
        self.exchange = exchange
        self.config = config or get_config()
        self.mtf_analyzer = MultiTimeframeAnalyzer(exchange, self.config)
        self.quality_rater = EnhancedSignalQualityRater(self.config)

    async def analyze_symbol(self, symbol: str) -> Optional[TradeSignal]:
        """
        Полный анализ символа с улучшенной логикой
        """
        try:
            logger.info(f"🔍 Анализ {symbol}")

            # 1. MTF анализ
            mtf_result = await self.mtf_analyzer.analyze_all_timeframes(symbol)

            # Проверяем сигнал
            if mtf_result['final_signal'] == 'none':
                logger.debug(f"Нет сигнала для {symbol}")
                return None

            confidence = mtf_result.get('confidence', 0)
            if confidence < 0.4:  # Порог уверенности
                logger.info(f"⏭️  {symbol}: уверенность {confidence:.2f} < 0.4")
                return None

            # 2. Получаем данные для расчетов
            ticker = await self.exchange.fetch_ticker(symbol)
            current_price = ticker['last']
            volume_24h = ticker['quoteVolume'] or ticker['baseVolume'] * current_price

            # 3. Рассчитываем уровни TP/SL
            levels = await self._calculate_trade_levels(
                symbol, current_price, mtf_result['final_signal']
            )

            if not levels:
                logger.warning(f"Не удалось рассчитать уровни для {symbol}")
                return None

            # 4. Оцениваем качество
            quality_data = {
                'symbol': symbol,
                'signal_type': mtf_result['final_signal'],
                'entry_price': current_price,
                'stop_loss': levels['stop_loss'],
                'take_profit_1': levels['take_profit_1'],
                'take_profit_2': levels['take_profit_2'],
                'volume_24h': volume_24h,
                'rsi': mtf_result.get('rsi', 50),
                'atr': levels.get('atr', current_price * 0.01),
                'pattern_score': mtf_result.get('pattern_score', 0.0),
                'confidence': confidence
            }

            quality_report = self.quality_rater.rate_signal(
                quality_data,
                mtf_result.get('timeframe_results', {})
            )

            # 5. Фильтрация по качеству
            strength_required = {
                'ULTRA': 5, 'STRONG': 4, 'HIGH': 3, 'MEDIUM': 2, 'LOW': 1, 'WEAK': 0
            }

            signal_strength = quality_report['strength'].value
            min_strength = strength_required.get(self.config.MIN_SIGNAL_QUALITY, 2)

            if signal_strength < min_strength:
                logger.info(f"⏭️  {symbol}: качество {quality_report['strength_name']} ниже требуемого {self.config.MIN_SIGNAL_QUALITY}")
                return None

            # 6. Создаем TradeSignal
            signal = TradeSignal(
                symbol=symbol,
                side=SignalType(mtf_result['final_signal']),
                entry=float(current_price),
                sl=float(levels['stop_loss']),
                tp1=float(levels['take_profit_1']),
                tp2=float(levels['take_profit_2']),
                timestamp=datetime.now(timezone.utc),
                confidence=float(confidence),
                quality_rating=quality_report['strength_name'],
                quality_score=float(quality_report['percentage']),
                volume_24h=float(volume_24h),
                quality_report=quality_report,
                atr=float(levels.get('atr', current_price * 0.01)),
                rsi_value=float(mtf_result.get('rsi', 50)),
                timeframe_analysis=mtf_result.get('timeframe_results', {})
            )

            logger.info(
                f"✅ Сигнал {symbol}: {signal.side.value}, "
                f"Качество: {signal.quality_rating} ({signal.quality_score:.1f}%), "
                f"Confidence: {signal.confidence:.2f}"
            )

            return signal

        except Exception as e:
            logger.error(f"❌ Ошибка анализа {symbol}: {e}", exc_info=True)
            return None

    async def _calculate_trade_levels(self, symbol: str, current_price: float, signal_type: str) -> Dict[str, float]:
        """Рассчитывает уровни TP/SL на основе ATR"""
        try:
            # Получаем данные для ATR
            ohlcv = await self.exchange.fetch_ohlcv(symbol, '1h', limit=100)
            df = create_dataframe(ohlcv)

            # Рассчитываем ATR
            if len(df) >= 14:
                from utils.data_helpers import calculate_indicators
                df = calculate_indicators(df)
                atr = float(df['atr'].iloc[-1]) if 'atr' in df.columns else current_price * 0.01
            else:
                atr = current_price * 0.01

            # Базовая волатильность
            volatility_ratio = atr / current_price

            # Рассчитываем уровни
            if signal_type == 'BUY':
                stop_loss = current_price * (1 - volatility_ratio * 1.5)
                take_profit_1 = current_price * (1 + volatility_ratio * 1.0)
                take_profit_2 = current_price * (1 + volatility_ratio * 2.0)
            else:  # SELL
                stop_loss = current_price * (1 + volatility_ratio * 1.5)
                take_profit_1 = current_price * (1 - volatility_ratio * 1.0)
                take_profit_2 = current_price * (1 - volatility_ratio * 2.0)

            # Округляем до разумных значений
            def round_price(price: float) -> float:
                if price > 1000:
                    return round(price, 1)
                elif price > 100:
                    return round(price, 2)
                elif price > 10:
                    return round(price, 3)
                elif price > 1:
                    return round(price, 4)
                else:
                    return round(price, 6)

            return {
                'stop_loss': round_price(stop_loss),
                'take_profit_1': round_price(take_profit_1),
                'take_profit_2': round_price(take_profit_2),
                'atr': atr,
                'volatility_percent': volatility_ratio * 100
            }

        except Exception as e:
            logger.error(f"Ошибка расчета уровней для {symbol}: {e}")
            # Fallback значения
            if signal_type == 'BUY':
                return {
                    'stop_loss': current_price * 0.98,
                    'take_profit_1': current_price * 1.02,
                    'take_profit_2': current_price * 1.04,
                    'atr': current_price * 0.01
                }
            else:
                return {
                    'stop_loss': current_price * 1.02,
                    'take_profit_1': current_price * 0.98,
                    'take_profit_2': current_price * 0.96,
                    'atr': current_price * 0.01
                }