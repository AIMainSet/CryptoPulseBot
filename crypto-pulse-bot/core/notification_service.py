"""
Сервис отправки уведомлений. Отвечает только за коммуникацию с пользователями.
"""
import asyncio
import logging
import os
from typing import List, Dict, Any, Optional
from datetime import datetime

import pandas as pd
from aiogram import Bot
from aiogram.types import FSInputFile

from core.chart_gen import create_signal_chart
from core.formatter import EnhancedSignalFormatter
from models.trade_signal import TradeSignal
from database import async_session, User
from sqlalchemy import select
from services.risk_manager import RiskManager

logger = logging.getLogger(__name__)


async def get_recipients_for_symbol(symbol: str) -> List[User]:
    """Получить список получателей для конкретной пары"""
    try:
        async with async_session() as session:
            result = await session.execute(
                select(User)
                .where(User.status == "PREMIUM")
                .where(User.is_banned == False)
                .where(User.selected_pairs.isnot(None))
            )

            users = result.scalars().all()

            # Фильтруем по выбранным парам
            filtered = []
            for user in users:
                if not user.selected_pairs:
                    continue

                user_pairs = [p.strip().upper() for p in user.selected_pairs.split(",")]
                if symbol.upper() in user_pairs:
                    filtered.append(user)

            logger.debug(f"Найдено {len(filtered)} получателей для {symbol}")
            return filtered

    except Exception as e:
        logger.error(f"Ошибка получения получателей: {e}")
        return []


async def _generate_chart_async(signal: TradeSignal) -> Optional[str]:
    """Асинхронно сгенерировать график"""
    try:
        # Для графика нужны данные с биржи
        # В реальном коде здесь был бы вызов exchange
        # Пока возвращаем None, так как это требует доработки
        return None

    except Exception as e:
        logger.warning(f"Не удалось сгенерировать график: {e}")
        return None


def _create_personalized_message(
        user: User,
        signal: TradeSignal,
        base_text: str,
        risk_check: Dict[str, Any]
) -> str:
    """Создать персонализированное сообщение для пользователя"""
    signal_risk_pct = abs(signal.entry - signal.sl) / signal.entry * 100

    personalized_section = (
        f"\n\n💰 *ВАШ РАСЧЕТ:*\n"
        f"• Депозит: `${user.deposit or 1000:.2f}`\n"
        f"• Риск на сделку: `{user.risk_per_trade or 1.0}%`\n"
        f"• Размер позиции: `{risk_check.get('position_size', 0):.2f}` USDT\n"
        f"• Риск в $: `${risk_check.get('position_size', 0) * signal_risk_pct / 100:.2f}`\n"
        f"• Дневной риск использован: `{user.daily_risk_used or 0:.2f}%` из `{user.daily_risk_limit or 2.0}%`"
    )

    # Добавляем предупреждение если риск высокий
    if signal_risk_pct > 3:
        personalized_section += "\n⚠️ *Внимание:* Высокий риск на сделку!"

    return base_text + personalized_section


class NotificationService:
    """Сервис отправки уведомлений"""

    def __init__(self, bot: Bot, risk_manager: RiskManager = None):
        self.exchange = None
        self.bot = bot
        self.risk_manager = risk_manager or RiskManager()
        self.formatter = EnhancedSignalFormatter()

        # Статистика отправки
        self.stats = {
            'total_sent': 0,
            'total_failed': 0,
            'last_sent': None
        }

    async def prepare_signal_content(self, signal: TradeSignal) -> Optional[Dict[str, Any]]:
        """Подготовить контент для отправки сигнала"""
        try:
            # Конвертируем TradeSignal в словарь для форматирования
            signal_dict = {
                'symbol': signal.symbol,
                'side': signal.side.value,
                'entry': signal.entry,
                'tp1': signal.tp1,
                'tp2': signal.tp2,
                'sl': signal.sl,
                'confidence': signal.confidence,
                'quality_rating': signal.quality_rating,
                'quality_score': signal.quality_score,
                'quality_report': signal.quality_report,
                'timeframe_analysis': signal.timeframe_analysis,
                'timestamp': signal.timestamp
            }

            # Форматируем текст
            text = self.formatter.format_signal_html(signal_dict)

            # Генерируем график
            chart_path = await self._generate_chart(signal)

            return {
                'text': text,
                'chart_path': chart_path,
                'parse_mode': 'HTML',  # Используем HTML для лучшего форматирования
                'signal_dict': signal_dict
            }

        except Exception as e:
            logger.error(f"Ошибка подготовки контента: {e}")
            return None

    async def _generate_chart(self, signal: TradeSignal) -> Optional[str]:
        """Генерация графика для сигнала"""
        try:
            # Получаем данные для графика (последние 100 свечей на 1h)
            ohlcv = await self.exchange.fetch_ohlcv(signal.symbol, '1h', limit=100)

            # Создаем DataFrame
            df = pd.DataFrame(ohlcv, columns=['timestamp', 'open', 'high', 'low', 'close', 'volume'])

            # Подготавливаем данные для графика
            signal_data = {
                'symbol': signal.symbol,
                'side': signal.side.value,
                'entry': signal.entry,
                'tp1': signal.tp1,
                'sl': signal.sl
            }

            # Генерируем график
            chart_path = create_signal_chart(df, signal_data)

            return chart_path

        except Exception as e:
            logger.warning(f"Не удалось сгенерировать график: {e}")
            return None

    async def send_signal_to_user(
            self,
            user: User,
            signal: TradeSignal,
            content: Dict[str, Any]
    ) -> Dict[str, Any]:
        """
        Отправить сигнал конкретному пользователю.
        Возвращает словарь с результатом отправки.
        """
        result = {
            'user_id': user.user_id,
            'success': False,
            'reason': '',
            'position_size': 0,
            'risk_amount': 0
        }

        try:
            # 1. Проверяем лимиты риска
            signal_risk_pct = abs(signal.entry - signal.sl) / signal.entry * 100

            risk_check = await self.risk_manager.check_user_limits(
                user_id=user.id,
                signal_risk=signal_risk_pct
            )

            if not risk_check['allowed']:
                result['reason'] = risk_check['reason']
                logger.debug(f"⛔ Пропуск {user.user_id}: {risk_check['reason']}")
                return result

            # 2. Форматируем персонализированное сообщение
            personalized_text = _create_personalized_message(
                user, signal, content['text'], risk_check
            )

            # 3. Отправляем сообщение
            if content.get('chart_path') and os.path.exists(content['chart_path']):
                await self.bot.send_photo(
                    user.user_id,
                    photo=FSInputFile(content['chart_path']),
                    caption=personalized_text,
                    parse_mode="Markdown"
                )
            else:
                await self.bot.send_message(
                    user.user_id,
                    personalized_text,
                    parse_mode="Markdown"
                )

            # 4. Обновляем риск пользователя
            await self.risk_manager.update_daily_risk(
                user_id=user.id,
                risk_amount=signal_risk_pct * (user.risk_per_trade / 100)
            )

            # 5. Обновляем статистику
            result.update({
                'success': True,
                'position_size': risk_check['position_size'],
                'risk_amount': signal_risk_pct * (user.risk_per_trade / 100)
            })

            self.stats['total_sent'] += 1
            self.stats['last_sent'] = datetime.now()

            logger.debug(f"✅ Отправлено пользователю {user.user_id}")

        except Exception as e:
            result['reason'] = str(e)
            self.stats['total_failed'] += 1
            logger.error(f"❌ Ошибка отправки пользователю {user.user_id}: {e}")

        return result

    async def broadcast_signal(self, signal: TradeSignal) -> Dict[str, Any]:
        """
        Рассылка сигнала всем подписанным пользователям.
        Возвращает статистику отправки.
        """
        results = {
            'total_recipients': 0,
            'successful': 0,
            'failed': 0,
            'skipped': 0,
            'errors': []
        }

        try:
            # 1. Подготавливаем контент (один раз для всех)
            content = await self.prepare_signal_content(signal)
            if not content:
                results['errors'].append('Не удалось подготовить контент')
                return results

            # 2. Получаем получателей
            recipients = await get_recipients_for_symbol(signal.symbol)
            results['total_recipients'] = len(recipients)

            if not recipients:
                logger.info(f"⏭️ Нет получателей для {signal.symbol}")
                return results

            # 3. Отправляем каждому пользователю
            logger.info(f"📤 Рассылка сигнала {signal.symbol} для {len(recipients)} пользователей...")

            # Ограничиваем параллельность для избежания rate limits
            batch_size = 20
            for i in range(0, len(recipients), batch_size):
                batch = recipients[i:i + batch_size]

                # Создаем задачи для батча
                tasks = []
                for user in batch:
                    task = self.send_signal_to_user(user, signal, content)
                    tasks.append(task)

                # Ждем завершения батча
                batch_results = await asyncio.gather(*tasks, return_exceptions=True)

                # Обрабатываем результаты
                for result in batch_results:
                    if isinstance(result, Exception):
                        results['failed'] += 1
                        results['errors'].append(str(result))
                        continue

                    if result.get('success'):
                        results['successful'] += 1
                    else:
                        results['failed'] += 1
                        if result.get('reason'):
                            results['errors'].append(result['reason'])

                # Пауза между батчами
                if i + batch_size < len(recipients):
                    await asyncio.sleep(1)

            logger.info(f"📊 Рассылка завершена. Успешно: {results['successful']}, "
                        f"Ошибок: {results['failed']}")

        except Exception as e:
            logger.error(f"❌ Критическая ошибка рассылки: {e}", exc_info=True)
            results['errors'].append(f"Критическая ошибка: {str(e)}")

        return results

    async def send_text_message(
            self,
            telegram_id: int,
            text: str,
            parse_mode: str = "Markdown"
    ) -> bool:
        """Отправить текстовое сообщение"""
        try:
            await self.bot.send_message(telegram_id, text, parse_mode=parse_mode)
            return True
        except Exception as e:
            logger.error(f"Ошибка отправки сообщения {telegram_id}: {e}")
            return False

    def get_stats(self) -> Dict[str, Any]:
        """Получить статистику сервиса"""
        return {
            **self.stats,
            'timestamp': datetime.now().isoformat()
        }