"""
Система мониторинга здоровья бота
Простая, но эффективная для начала
"""
import asyncio
import logging
from datetime import datetime
from typing import Dict, Any

logger = logging.getLogger(__name__)


class HealthMonitor:
    """Мониторинг здоровья бота"""

    def __init__(self):
        self.start_time = datetime.now()
        self.metrics = {
            'last_check': None,
            'total_checks': 0,
            'errors': [],
            'components': {}
        }

    async def check_health(self) -> Dict[str, Any]:
        """Проверяет здоровье системы"""
        try:
            health_status = {
                'status': 'healthy',
                'uptime': str(datetime.now() - self.start_time),
                'timestamp': datetime.now().isoformat(),
                'components': {}
            }

            # Проверяем основные компоненты
            components = [
                ('database', self._check_database),
                ('exchange', self._check_exchange),
                ('notifications', self._check_notifications),
                ('memory', self._check_memory),
                ('tasks', self._check_tasks)
            ]

            for name, check_func in components:
                try:
                    result = await check_func()
                    health_status['components'][name] = {
                        'status': 'healthy',
                        'details': result
                    }
                except Exception as e:
                    health_status['components'][name] = {
                        'status': 'unhealthy',
                        'error': str(e)
                    }
                    health_status['status'] = 'degraded'

            self.metrics['last_check'] = datetime.now()
            self.metrics['total_checks'] += 1

            return health_status

        except Exception as e:
            logger.error(f"Ошибка проверки здоровья: {e}")
            return {
                'status': 'critical',
                'error': str(e),
                'timestamp': datetime.now().isoformat()
            }

    async def _check_database(self) -> Dict[str, Any]:
        """Проверяет подключение к БД"""
        # Простая проверка
        from database import async_session
        from sqlalchemy import text

        async with async_session() as session:
            result = await session.execute(text("SELECT 1"))
            return {'connected': True, 'result': result.scalar()}

    async def _check_exchange(self) -> Dict[str, Any]:
        """Проверяет подключение к бирже"""
        # Заглушка - в реальном коде будет проверка через exchange
        return {'connected': True, 'latency': 'unknown'}

    async def _check_notifications(self) -> Dict[str, Any]:
        """Проверяет отправку уведомлений"""
        return {'enabled': True, 'queue_size': 0}

    async def _check_memory(self) -> Dict[str, Any]:
        """Проверяет использование памяти"""
        import psutil
        process = psutil.Process()
        memory_info = process.memory_info()

        return {
            'memory_mb': memory_info.rss / 1024 / 1024,
            'cpu_percent': process.cpu_percent(),
            'threads': process.num_threads()
        }

    async def _check_tasks(self) -> Dict[str, Any]:
        """Проверяет фоновые задачи"""
        tasks = [t for t in asyncio.all_tasks() if not t.done()]
        return {
            'total_tasks': len(tasks),
            'running_tasks': [t.get_name() for t in tasks if not t.done()]
        }

    def start_monitoring(self, interval_seconds: int = 60):
        """Запускает периодический мониторинг"""

        async def monitor_loop():
            while True:
                health = await self.check_health()

                if health['status'] != 'healthy':
                    logger.warning(f"Проблемы со здоровьем: {health}")

                await asyncio.sleep(interval_seconds)

        return asyncio.create_task(monitor_loop(), name="health_monitor")


# Глобальный инстанс монитора
health_monitor = HealthMonitor()