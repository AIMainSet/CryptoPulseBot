"""
Улучшенный мультитаймфреймовый анализатор с системой самообучения и обнаружением паттернов
"""
import logging
import asyncio
import json
import pickle
from typing import Dict, List, Tuple, Optional, Any
from datetime import datetime
import pandas as pd
from pathlib import Path
from collections import OrderedDict
from config import get_config
from utils.data_helpers import create_dataframe, calculate_indicators, detect_divergence, calculate_risk_reward

logger = logging.getLogger(__name__)


class SelfLearningAnalyzer:
    """Компонент самообучения анализатора"""

    def __init__(self, model_path: str = "./ml_models/mtf_analyzer.pkl"):
        self.model_path = Path(model_path)
        self.model_path.parent.mkdir(exist_ok=True)

        # Статистика для обучения
        self.pattern_stats = {
            'rsi_divergence': {'success': 0, 'total': 0, 'accuracy': 0.0},
            'ema_crossover': {'success': 0, 'total': 0, 'accuracy': 0.0},
            'macd_crossover': {'success': 0, 'total': 0, 'accuracy': 0.0},
            'volume_spike': {'success': 0, 'total': 0, 'accuracy': 0.0},
            'support_resistance': {'success': 0, 'total': 0, 'accuracy': 0.0}
        }

        # Веса паттернов (будут обновляться при обучении)
        self.pattern_weights = {
            'rsi_divergence': 0.3,
            'ema_crossover': 0.25,
            'macd_crossover': 0.2,
            'support_resistance': 0.15,
            'volume_spike': 0.1
        }

        # Приоритет таймфреймов (также может обновляться)
        self.tf_priority = {
            '4h': 0.4,  # Старший ТФ - самый важный
            '1h': 0.35,  # Основной ТФ
            '15m': 0.25  # Младший ТФ
        }

        self.load_model()

    def save_model(self):
        """Сохраняет модель на диск"""
        try:
            model_data = {
                'pattern_stats': self.pattern_stats,
                'pattern_weights': self.pattern_weights,
                'tf_priority': self.tf_priority,
                'updated_at': datetime.now().isoformat()
            }

            with open(self.model_path, 'wb') as f:
                pickle.dump(model_data, f)

            # Также сохраняем в JSON для отладки
            json_path = self.model_path.with_suffix('.json')
            with open(json_path, 'w') as f:
                json.dump(model_data, f, indent=2, default=str)

            logger.info(f"Модель сохранена: {self.model_path}")
        except Exception as e:
            logger.error(f"Ошибка сохранения модели: {e}")

    def load_model(self):
        """Загружает модель с диска"""
        try:
            if self.model_path.exists():
                with open(self.model_path, 'rb') as f:
                    model_data = pickle.load(f)

                self.pattern_stats = model_data.get('pattern_stats', self.pattern_stats)
                self.pattern_weights = model_data.get('pattern_weights', self.pattern_weights)
                self.tf_priority = model_data.get('tf_priority', self.tf_priority)

                logger.info(f"Модель загружена: {self.model_path}")
        except Exception as e:
            logger.error(f"Ошибка загрузки модели: {e}")

    def update_pattern_statistics(self, pattern_type: str, success: bool):
        """Обновляет статистику паттерна"""
        if pattern_type in self.pattern_stats:
            stats = self.pattern_stats[pattern_type]
            stats['total'] += 1
            if success:
                stats['success'] += 1
            stats['accuracy'] = stats['success'] / stats['total'] if stats['total'] > 0 else 0.0

    def adjust_weights_based_on_performance(self):
        """Корректирует веса на основе статистики успешности"""
        total_accuracy = sum(stats['accuracy'] for stats in self.pattern_stats.values())

        if total_accuracy > 0:
            for pattern_type in self.pattern_weights:
                accuracy = self.pattern_stats[pattern_type]['accuracy']
                # Вес пропорционален точности паттерна
                self.pattern_weights[pattern_type] = accuracy / total_accuracy

            logger.debug(f"Веса скорректированы: {self.pattern_weights}")

    def get_pattern_score(self, patterns: List[Dict]) -> float:
        """Рассчитывает общий балл паттернов с учетом обученных весов"""
        if not patterns:
            return 0.0

        total_score = 0.0
        for pattern in patterns:
            pattern_type = pattern.get('type')
            weight = self.pattern_weights.get(pattern_type, 0.1)
            total_score += weight

        return min(total_score, 1.0)


class MultiTimeframeAnalyzer:
    """Исправленный анализатор с оптимизациями"""

    def __init__(self, exchange, config=None, timeframes: Optional[List[str]] = None):
        self.exchange = exchange
        self.config = config or get_config()
        self.timeframes = timeframes or ['15m', '1h', '4h']
        self.learning_system = SelfLearningAnalyzer()

        # Улучшенный кэш
        self.data_cache = OrderedDict()
        self.cache_max_size = 100  # Реалистичный размер кэша
        self.cache_ttl = self.config.CACHE_TTL_OHLCV

    async def analyze_all_timeframes(self, symbol: str) -> Dict[str, Any]:
        """Асинхронный анализ всех таймфреймов с кэшированием"""
        try:
            results = {}
            tasks = []

            # Создаем задачи для каждого ТФ
            for tf in self.timeframes:
                task = asyncio.create_task(
                    self._analyze_single_tf(symbol, tf),
                    name=f"{symbol}_{tf}"
                )
                tasks.append(task)
                # Небольшая задержка для избежания rate limits
                await asyncio.sleep(self.config.REQUEST_DELAY / 2)

            # Ждем завершения всех задач
            tf_results = await asyncio.gather(*tasks, return_exceptions=True)

            # Обрабатываем результаты
            for tf, result in zip(self.timeframes, tf_results):
                if isinstance(result, Exception):
                    logger.error(f"Ошибка анализа {symbol} на {tf}: {result}")
                    results[tf] = self._create_empty_result()
                else:
                    results[tf] = result

            # Рассчитываем консенсус
            consensus = self._calculate_enhanced_consensus(results)

            # Получаем RSI для основного таймфрейма (для обратной совместимости)
            main_tf_rsi = 50
            if '1h' in results and 'rsi' in results['1h']:
                main_tf_rsi = results['1h']['rsi']

            logger.info(
                f"📊 MTF анализ {symbol}: сигнал={consensus['final_signal']}, "
                f"уверенность={consensus['confidence']:.2f}, "
                f"паттернов={consensus.get('total_patterns', 0)}"
            )

            return {
                'timeframe_results': results,
                'final_signal': consensus['final_signal'],
                'confidence': consensus['confidence'],
                'has_strong_patterns': consensus.get('has_strong_patterns', False),
                'patterns_summary': consensus.get('patterns_summary', {}),
                'pattern_score': consensus.get('pattern_score', 0),
                'rsi': main_tf_rsi,  # ✅ Добавляем для обратной совместимости
                'symbol': symbol,
                'timestamp': datetime.now().isoformat()
            }

        except Exception as e:
            logger.error(f"Критическая ошибка анализа {symbol}: {e}")
            return {
                'timeframe_results': {},
                'final_signal': 'none',
                'confidence': 0,
                'has_strong_patterns': False,
                'pattern_score': 0,
                'rsi': 50,
                'symbol': symbol,
                'timestamp': datetime.now().isoformat()
            }

    async def _analyze_single_tf(self, symbol: str, timeframe: str) -> Dict[str, Any]:
        """Анализирует один таймфрейм"""
        try:
            # Пытаемся получить из кэша
            cache_key = f"{symbol}_{timeframe}"
            cached_data = await self._get_cached_data(cache_key)

            if cached_data:
                ohlcv = cached_data
                logger.debug(f"Используем кэш для {symbol} {timeframe}")
            else:
                # Загружаем данные
                ohlcv = await self.exchange.fetch_ohlcv(symbol, timeframe, limit=300)
                await self._cache_data(cache_key, ohlcv)

            # Проверяем данные
            if len(ohlcv) < 50:
                logger.warning(f"Недостаточно данных: {len(ohlcv)} свечей")
                return self._create_empty_result()

            # Создаем DataFrame и рассчитываем индикаторы
            df = create_dataframe(ohlcv)
            df = calculate_indicators(df)

            # Анализируем
            result = self._analyze_timeframe(df, symbol, timeframe)
            return result

        except Exception as e:
            logger.error(f"Ошибка анализа {symbol} {timeframe}: {e}")
            return self._create_empty_result()

    def _analyze_timeframe(self, df: pd.DataFrame, symbol: str, timeframe: str) -> Dict[str, Any]:
        """Анализирует DataFrame таймфрейма"""
        try:
            if len(df) < 30:
                return self._create_empty_result()

            # Определяем тренд
            trend = self._determine_trend(df)

            # Определяем сигнал
            signal, strength = self._determine_signal(df)

            # Обнаруживаем паттерны
            patterns = self._detect_patterns(df)
            pattern_score = self.learning_system.get_pattern_score(patterns)

            # Корректируем силу
            adjusted_strength = min(strength * (1 + pattern_score), 1.0)

            # Получаем индикаторы
            latest = df.iloc[-1]
            rsi = float(latest['rsi']) if 'rsi' in df.columns and not pd.isna(latest['rsi']) else 50

            return {
                'trend': trend,
                'signal': signal,
                'strength': strength,
                'adjusted_strength': adjusted_strength,
                'patterns': patterns,
                'pattern_score': pattern_score,
                'price': float(latest['close']),
                'rsi': rsi,
                'ema_trend': self._get_ema_trend(df),
                'timeframe': timeframe,
                'timestamp': datetime.now().isoformat()
            }

        except Exception as e:
            logger.error(f"Ошибка анализа таймфрейма: {e}")
            return self._create_empty_result()

    async def _get_cached_data(self, cache_key: str) -> Optional[list]:
        """Получает данные из кэша"""
        if cache_key in self.data_cache:
            cached = self.data_cache[cache_key]
            current_time = datetime.now().timestamp()

            if current_time - cached['timestamp'] < self.cache_ttl:
                # Обновляем позицию в LRU
                self.data_cache.move_to_end(cache_key)
                return cached['data']
            else:
                # Удаляем устаревшие
                del self.data_cache[cache_key]
        return None

    async def _cache_data(self, cache_key: str, data: list):
        """Сохраняет данные в кэш"""
        self.data_cache[cache_key] = {
            'data': data,
            'timestamp': datetime.now().timestamp()
        }
        self.data_cache.move_to_end(cache_key)

        # Очищаем старые записи
        await self._clean_cache()

    async def _clean_cache(self):
        """Очищает кэш"""
        current_time = datetime.now().timestamp()

        # Удаляем по TTL
        expired_keys = [
            k for k, v in self.data_cache.items()
            if current_time - v['timestamp'] > self.cache_ttl
        ]

        for key in expired_keys:
            if key in self.data_cache:
                del self.data_cache[key]

        # Удаляем по размеру (LRU)
        while len(self.data_cache) > self.cache_max_size:
            try:
                self.data_cache.popitem(last=False)
            except KeyError:
                break

    @staticmethod
    def _determine_signal(df: pd.DataFrame) -> Tuple[str, float]:
        """Улучшенное определение сигнала"""
        if len(df) < 2:
            return 'none', 0.0

        latest = df.iloc[-1]
        prev = df.iloc[-2]

        scores = {'BUY': 0.0, 'SELL': 0.0}

        # 1. RSI (30%)
        if 'rsi' in df.columns:
            rsi = latest['rsi']
            if not pd.isna(rsi):
                if rsi < 30:
                    scores['BUY'] += 0.3
                elif rsi > 70:
                    scores['SELL'] += 0.3
                elif 30 <= rsi <= 35:
                    scores['BUY'] += 0.15
                elif 65 <= rsi <= 70:
                    scores['SELL'] += 0.15

        # 2. EMA пересечение (40%)
        ema_columns = ['ema_20', 'ema_50']
        if all(col in df.columns for col in ema_columns):
            ema_20_latest = latest['ema_20']
            ema_50_latest = latest['ema_50']
            ema_20_prev = prev['ema_20']
            ema_50_prev = prev['ema_50']

            if not any(pd.isna(x) for x in [ema_20_latest, ema_50_latest, ema_20_prev, ema_50_prev]):
                if ema_20_latest > ema_50_latest and ema_20_prev <= ema_50_prev:
                    scores['BUY'] += 0.4
                elif ema_20_latest < ema_50_latest and ema_20_prev >= ema_50_prev:
                    scores['SELL'] += 0.4

        # 3. MACD гистограмма (30%)
        macd_hist_col = 'MACDh_12_26_9'
        if macd_hist_col in df.columns:
            macd_hist = latest[macd_hist_col]
            prev_macd_hist = prev[macd_hist_col]

            if not pd.isna(macd_hist) and not pd.isna(prev_macd_hist):
                if macd_hist > 0 > prev_macd_hist:
                    scores['BUY'] += 0.3
                elif macd_hist < 0 < prev_macd_hist:
                    scores['SELL'] += 0.3

        # Определяем победителя
        max_score = max(scores['BUY'], scores['SELL'])

        if max_score == 0:
            return 'none', 0.0

        if scores['BUY'] > scores['SELL']:
            return 'BUY', min(scores['BUY'], 1.0)
        elif scores['SELL'] > scores['BUY']:
            return 'SELL', min(scores['SELL'], 1.0)
        else:
            return 'none', 0.0

    @staticmethod
    def _create_empty_result() -> Dict[str, Any]:
        """Создает пустой результат анализа"""
        return {
            'trend': 'neutral',
            'signal': 'none',
            'strength': 0,
            'adjusted_strength': 0,
            'patterns': [],
            'pattern_score': 0,
            'price': 0,
            'rsi': 50,
            'ema_trend': 'neutral',
            'timestamp': datetime.now().isoformat()
        }

    @staticmethod
    def _determine_trend(df: pd.DataFrame) -> str:
        """Определяет тренд"""
        if len(df) < 1:
            return 'neutral'

        latest = df.iloc[-1]

        # Проверяем наличие EMA
        if 'ema_20' not in df.columns or 'ema_50' not in df.columns or 'ema_200' not in df.columns:
            return 'neutral'

        ema_20 = latest['ema_20']
        ema_50 = latest['ema_50']
        ema_200 = latest['ema_200']

        if pd.isna(ema_20) or pd.isna(ema_50) or pd.isna(ema_200):
            return 'neutral'

        if ema_20 > ema_50 > ema_200:
            return 'bullish'
        elif ema_20 < ema_50 < ema_200:
            return 'bearish'
        else:
            return 'neutral'

    @staticmethod
    def _get_ema_trend(df: pd.DataFrame) -> str:
        """Определяет тренд по EMA (аналогично _determine_trend для обратной совместимости)"""
        return MultiTimeframeAnalyzer._determine_trend(df)

    def _detect_patterns(self, df: pd.DataFrame) -> List[Dict[str, Any]]:
        """Обнаруживает торговые паттерны"""
        patterns = []

        try:
            # 1. Дивергенция RSI
            rsi_div = self._check_rsi_divergence(df)
            if rsi_div:
                patterns.append({
                    'type': 'rsi_divergence',
                    'direction': rsi_div,
                    'weight': self.learning_system.pattern_weights.get('rsi_divergence', 0.1),
                    'description': f'RSI divergence ({rsi_div})'
                })

            # 2. Спайк объема
            volume_spike = self._check_volume_spike(df)
            if volume_spike:
                patterns.append({
                    'type': 'volume_spike',
                    'direction': volume_spike,
                    'weight': self.learning_system.pattern_weights.get('volume_spike', 0.1),
                    'description': f'Volume spike ({volume_spike})'
                })

            # 3. Уровни поддержки/сопротивления
            sr_levels = self._check_support_resistance(df)
            if sr_levels:
                patterns.append({
                    'type': 'support_resistance',
                    'level': sr_levels,
                    'weight': self.learning_system.pattern_weights.get('support_resistance', 0.1),
                    'description': 'Significant S/R level'
                })

            # 4. Пересечение EMA
            ema_cross = self._check_ema_crossover(df)
            if ema_cross:
                patterns.append({
                    'type': 'ema_crossover',
                    'direction': ema_cross,
                    'weight': self.learning_system.pattern_weights.get('ema_crossover', 0.1),
                    'description': f'EMA crossover ({ema_cross})'
                })

            # 5. Пересечение MACD
            macd_cross = self._check_macd_crossover(df)
            if macd_cross:
                patterns.append({
                    'type': 'macd_crossover',
                    'direction': macd_cross,
                    'weight': self.learning_system.pattern_weights.get('macd_crossover', 0.1),
                    'description': f'MACD crossover ({macd_cross})'
                })

        except Exception as e:
            logger.error(f"Ошибка обнаружения паттернов: {e}")

        return patterns

    @staticmethod
    def _check_rsi_divergence(df: pd.DataFrame) -> Optional[str]:
        """Проверяет дивергенцию RSI"""
        if len(df) < 30 or 'rsi' not in df.columns:
            return None

        try:
            # Используем функцию из utils
            divergence = detect_divergence(df, lookback=10)

            if divergence.get('bullish_rsi_divergence'):
                return 'bullish'
            elif divergence.get('bearish_rsi_divergence'):
                return 'bearish'

        except Exception as e:
            logger.debug(f"Ошибка проверки дивергенции RSI: {e}")

        return None

    @staticmethod
    def _check_volume_spike(df: pd.DataFrame) -> Optional[str]:
        """Проверяет спайк объема"""
        if len(df) < 20 or 'volume' not in df.columns:
            return None

        try:
            current_volume = df['volume'].iloc[-1]
            avg_volume = df['volume'].rolling(20).mean().iloc[-1]

            if pd.isna(current_volume) or pd.isna(avg_volume) or avg_volume == 0:
                return None

            volume_ratio = current_volume / avg_volume

            if volume_ratio > 2.0:
                # Определяем направление по цене закрытия
                if df['close'].iloc[-1] > df['open'].iloc[-1]:
                    return 'bullish'
                else:
                    return 'bearish'

        except Exception as e:
            logger.debug(f"Ошибка проверки объема: {e}")

        return None

    @staticmethod
    def _check_support_resistance(df: pd.DataFrame) -> Optional[Dict[str, Any]]:
        """Проверяет уровни поддержки/сопротивления"""
        if len(df) < 50:
            return None

        try:
            current_price = df['close'].iloc[-1]

            # Простой метод определения уровней
            lookback = 20

            # Уровни сопротивления (локальные максимумы)
            resistance = df['high'].rolling(window=lookback, center=True).max()
            resistance_levels = []

            for i in range(lookback, len(df) - lookback):
                if df['high'].iloc[i] == resistance.iloc[i]:
                    resistance_levels.append(float(df['high'].iloc[i]))

            # Уровни поддержки (локальные минимумы)
            support = df['low'].rolling(window=lookback, center=True).min()
            support_levels = []

            for i in range(lookback, len(df) - lookback):
                if df['low'].iloc[i] == support.iloc[i]:
                    support_levels.append(float(df['low'].iloc[i]))

            # Находим ближайшие уровни
            nearest_resistance = None
            nearest_support = None

            if resistance_levels:
                nearest_resistance = min(resistance_levels, key=lambda x: abs(x - current_price))

            if support_levels:
                nearest_support = min(support_levels, key=lambda x: abs(x - current_price))

            return {
                'resistance': nearest_resistance,
                'support': nearest_support,
                'current_price': current_price
            }

        except Exception as e:
            logger.debug(f"Ошибка проверки S/R: {e}")

        return None

    @staticmethod
    def _check_ema_crossover(df: pd.DataFrame) -> Optional[str]:
        """Проверяет пересечение EMA"""
        if len(df) < 2:
            return None

        latest = df.iloc[-1]
        prev = df.iloc[-2]

        conditions_valid = all([
            'ema_20' in df.columns,
            'ema_50' in df.columns,
            not pd.isna(latest['ema_20']),
            not pd.isna(latest['ema_50']),
            not pd.isna(prev['ema_20']),
            not pd.isna(prev['ema_50'])
        ])

        if not conditions_valid:
            return None

        ema_20_latest = float(latest['ema_20'])
        ema_50_latest = float(latest['ema_50'])
        ema_20_prev = float(prev['ema_20'])
        ema_50_prev = float(prev['ema_50'])

        if ema_20_latest > ema_50_latest and ema_20_prev <= ema_50_prev:
            return 'bullish'
        elif ema_20_latest < ema_50_latest and ema_20_prev >= ema_50_prev:
            return 'bearish'

        return None

    @staticmethod
    def _check_macd_crossover(df: pd.DataFrame) -> Optional[str]:
        """Проверяет пересечение MACD"""
        if len(df) < 2:
            return None

        macd_line = 'MACD_12_26_9'
        signal_line = 'MACDs_12_26_9'

        if macd_line not in df.columns or signal_line not in df.columns:
            return None

        latest = df.iloc[-1]
        prev = df.iloc[-2]

        conditions_valid = all([
            not pd.isna(latest[macd_line]),
            not pd.isna(latest[signal_line]),
            not pd.isna(prev[macd_line]),
            not pd.isna(prev[signal_line])
        ])

        if not conditions_valid:
            return None

        macd_latest = float(latest[macd_line])
        signal_latest = float(latest[signal_line])
        macd_prev = float(prev[macd_line])
        signal_prev = float(prev[signal_line])

        if macd_latest > signal_latest and macd_prev <= signal_prev:
            return 'bullish'
        elif macd_latest < signal_latest and macd_prev >= signal_prev:
            return 'bearish'

        return None

    def _calculate_enhanced_consensus(self, results: Dict[str, Dict]) -> Dict[str, Any]:
        """Рассчитывает консенсус с учетом паттернов и весов"""
        signals = []
        total_weight = 0
        weighted_confidence = 0

        pattern_summary = {
            'total_patterns': 0,
            'pattern_types': set(),
            'strong_patterns': []
        }

        for tf, result in results.items():
            if result['signal'] != 'none':
                # Вес таймфрейма
                tf_weight = self.learning_system.tf_priority.get(tf, 0.1)

                # Учитываем паттерны в этом ТФ
                pattern_score = result.get('pattern_score', 0)
                adjusted_confidence = result.get('adjusted_strength', result['strength'])

                signals.append((result['signal'], tf_weight, pattern_score))
                weighted_confidence += adjusted_confidence * tf_weight
                total_weight += tf_weight

                # Собираем статистику по паттернам
                patterns = result.get('patterns', [])
                pattern_summary['total_patterns'] += len(patterns)
                for pattern in patterns:
                    pattern_summary['pattern_types'].add(pattern.get('type', 'unknown'))
                    if pattern.get('weight', 0) > 0.2:  # Сильный паттерн
                        pattern_summary['strong_patterns'].append({
                            'type': pattern.get('type'),
                            'direction': pattern.get('direction'),
                            'timeframe': tf
                        })

        if not signals or total_weight == 0:
            return {
                'final_signal': 'none',
                'confidence': 0,
                'has_strong_patterns': False,
                'pattern_score': 0,
                'patterns_summary': pattern_summary,
                'total_patterns': 0
            }

        # Подсчитываем голоса с весами
        vote_count = {'BUY': 0.0, 'SELL': 0.0}
        for signal, weight, pattern_score in signals:
            vote_count[signal] += weight * (1 + pattern_score)  # Паттерны усиливают голос

        # Определяем победителя
        if vote_count['BUY'] > vote_count['SELL']:
            final_signal = 'BUY'
            confidence = min(vote_count['BUY'] / total_weight, 1.0)
        elif vote_count['SELL'] > vote_count['BUY']:
            final_signal = 'SELL'
            confidence = min(vote_count['SELL'] / total_weight, 1.0)
        else:
            final_signal = 'none'
            confidence = 0

        # Рассчитываем общий балл паттернов
        pattern_score = sum(result.get('pattern_score', 0) for result in results.values()) / len(results) if results else 0

        # Дополнительно усиливаем уверенность при наличии сильных паттернов
        if pattern_summary['strong_patterns']:
            confidence = min(confidence * 1.2, 1.0)  # +20% за сильные паттерны

        return {
            'final_signal': final_signal,
            'confidence': confidence,
            'has_strong_patterns': len(pattern_summary['strong_patterns']) > 0,
            'pattern_score': pattern_score,
            'patterns_summary': pattern_summary,
            'total_patterns': pattern_summary['total_patterns']
        }

    async def analyze_single_timeframe(self, symbol: str, timeframe: str = '1h') -> Dict[str, Any]:
        """Упрощенный анализ на одном таймфрейме (fallback)"""
        try:
            result = await self._analyze_single_tf(symbol, timeframe)
            return result
        except Exception as e:
            logger.error(f"Ошибка упрощенного анализа {symbol}: {e}")
            return self._create_empty_result()

    def update_learning(self, symbol: str, signal_result: Dict[str, Any], success: bool):
        """
        Обновляет систему обучения на основе результата сигнала

        Args:
            symbol: Торговая пара
            signal_result: Результат анализа сигнала
            success: Успешен ли был сигнал (True/False)
        """
        try:
            timeframe_results = signal_result.get('timeframe_results', {})

            for tf, result in timeframe_results.items():
                patterns = result.get('patterns', [])

                for pattern in patterns:
                    pattern_type = pattern.get('type')
                    if pattern_type:
                        self.learning_system.update_pattern_statistics(pattern_type, success)

            # Корректируем веса на основе статистики
            self.learning_system.adjust_weights_based_on_performance()

            # Сохраняем обновленную модель
            self.learning_system.save_model()

            logger.info(f"Обучение обновлено для {symbol}: успех={success}")

        except Exception as e:
            logger.error(f"Ошибка обновления обучения: {e}")

    def get_learning_stats(self) -> Dict[str, Any]:
        """Возвращает статистику обучения"""
        return {
            'pattern_stats': self.learning_system.pattern_stats,
            'pattern_weights': self.learning_system.pattern_weights,
            'tf_priority': self.learning_system.tf_priority
        }