"""
risk_manager - система управления рисками
"""

import asyncio
import logging
from datetime import datetime, timezone, timedelta
from typing import Dict
from sqlalchemy import select, update
from database import User, SignalHistory, async_session

logger = logging.getLogger(__name__)


class RiskManager:
    def __init__(self):
        self.daily_reset_task = None

    async def check_user_limits(self, user_id: int, signal_risk: float) -> Dict[str, bool | str | float]:
        """
        Проверяет лимиты пользователя перед отправкой сигнала

        Возвращает: {
            'allowed': bool,
            'reason': str (если not allowed),
            'position_size': float (если allowed)
        }
        """
        async with async_session() as session:
            user = await session.get(User, user_id)
            if not user:
                return {'allowed': False, 'reason': 'Пользователь не найден'}

            # Ежедневный сброс через планировщик, здесь просто проверяем
            daily_risk_limit = user.daily_risk_limit or 2.0  # 2% по умолчанию
            if user.daily_risk_used + signal_risk > daily_risk_limit:
                return {
                    'allowed': False,
                    'reason': f'Достигнут дневной лимит риска ({daily_risk_limit}%)'
                }

            open_positions_query = select(SignalHistory).where(
                SignalHistory.user_id == user_id,
                SignalHistory.status.in_(['OPEN', 'PARTIAL'])
            )
            open_positions = await session.execute(open_positions_query)
            open_count = len(open_positions.scalars().all())

            max_positions = user.max_open_positions or 5
            if open_count >= max_positions:
                return {
                    'allowed': False,
                    'reason': f'Достигнут лимит открытых позиций ({max_positions})'
                }

            position_size = self.calculate_position_size(
                user.deposit or 1000.0,
                signal_risk,
                user.risk_per_trade or 1.0
            )

            return {
                'allowed': True,
                'position_size': position_size,
                'reason': 'Лимиты в порядке'
            }

    @staticmethod
    def calculate_position_size(deposit: float, signal_risk: float, risk_per_trade: float) -> float:
        """
        Рассчитывает размер позиции на основе:
        - Депозита пользователя
        - Риска на сделку (в процентах)
        - Стоп-лосса сигнала
        """
        if signal_risk == 0:
            return 0.0
        position_size = (deposit * risk_per_trade / 100) / (signal_risk / 100)
        return round(position_size, 2)

    @staticmethod
    async def update_daily_risk(user_id: int, risk_amount: float):
        """Обновляет использованный дневной риск"""
        async with async_session() as session:
            user = await session.get(User, user_id)
            if user:
                user.daily_risk_used = (user.daily_risk_used or 0.0) + risk_amount
                await session.commit()
                logger.info(f"Обновлен дневной риск для {user_id}: {user.daily_risk_used}%")

    async def start_daily_reset_scheduler(self):
        """Запускает задачу для ежедневного сброса рисков"""

        async def reset_loop():
            while True:
                try:
                    # Ждем до следующего дня в 00:00 UTC
                    now = datetime.now(timezone.utc)
                    tomorrow = (now + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
                    seconds_until_tomorrow = (tomorrow - now).total_seconds()

                    # Спим до полуночи UTC
                    await asyncio.sleep(seconds_until_tomorrow)

                    logger.info("🔄 Сброс дневных рисков всех пользователей...")

                    async with async_session() as session:
                        # Сбрасываем дневные риски всем пользователям
                        await session.execute(
                            update(User)
                            .values(
                                daily_risk_used=0.0,
                                risk_reset_time=datetime.now(timezone.utc) + timedelta(days=1)
                            )
                        )
                        await session.commit()

                        logger.info("✅ Дневные риски сброшены")

                except asyncio.CancelledError:
                    logger.info("🛑 Сброс рисков остановлен")
                    break
                except Exception as e:
                    logger.error(f"❌ Ошибка в reset_loop: {e}")
                    await asyncio.sleep(3600)  # Ждем час при ошибке

        if not self.daily_reset_task or self.daily_reset_task.done():
            self.daily_reset_task = asyncio.create_task(reset_loop())
            logger.info("✅ Планировщик сброса рисков запущен")

    async def stop_daily_reset_scheduler(self):
        """Останавливает задачу сброса рисков"""
        if self.daily_reset_task and not self.daily_reset_task.done():
            self.daily_reset_task.cancel()
            try:
                await self.daily_reset_task
            except asyncio.CancelledError:
                pass
            logger.info("🛑 Планировщик сброса рисков остановлен")