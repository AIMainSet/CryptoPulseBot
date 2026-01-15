from aiogram import Router, F, Bot
from aiogram.types import Message
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup

from core.market_worker import MarketWorker
from database import get_all_users, get_total_users_count, set_user_premium, set_user_ban
from config import get_config
import logging
import asyncio

router = Router()

# Получаем конфиг при загрузке модуля
config = get_config()


# Состояния для админки
class AdminStates(StatesGroup):
    waiting_for_broadcast = State()


# --- ПАНЕЛЬ УПРАВЛЕНИЯ ---

@router.message(Command("admin"), F.from_user.id.in_(config.admin_ids_list))  # ← Используем config
async def admin_panel(message: Message):
    count = await get_total_users_count()
    await message.answer(
        f"👑 **Админ-панель**\n\n"
        f"👥 Всего пользователей в базе: {count}\n\n"
        f"**Доступные команды:**\n"
        f"📢 /broadcast — отправить сообщение всем\n"
        f"💎 `/give_premium ID` — выдать подписку"
    )


# --- РАССЫЛКА ---

@router.message(Command("broadcast"), F.from_user.id.in_(config.admin_ids_list))
async def broadcast_start(message: Message, state: FSMContext):
    await message.answer("📝 Введите текст для рассылки всем пользователям:\n\nДля отмены напишите /cancel")
    await state.set_state(AdminStates.waiting_for_broadcast)


@router.message(AdminStates.waiting_for_broadcast, F.from_user.id.in_(config.admin_ids_list))
async def broadcast_process(message: Message, state: FSMContext, bot: Bot):
    # Если админ нажал кнопку меню или команду во время ввода
    if message.text.startswith('/'):
        if message.text == '/cancel':
            await state.clear()
            return await message.answer("🚫 Рассылка отменена.")

    users = await get_all_users()
    await message.answer(f"📢 Начинаю рассылку на {len(users)} пользователей...")

    count = 0
    for user in users:
        try:
            # Отправляем сообщение
            await bot.send_message(user.user_id, message.text)
            count += 1
            # Небольшая пауза, чтобы Telegram не заблокировал за спам
            await asyncio.sleep(0.05)
        except Exception as e:
            logging.error(f"Не удалось отправить сообщение {user.user_id}: {e}")

    await state.clear()
    await message.answer(f"✅ Рассылка завершена!\n📊 Доставлено: {count} из {len(users)}")


# Тест анализа
@router.message(Command("test_analysis"), F.from_user.id.in_(config.admin_ids_list))
async def test_analysis(message: Message, market_worker: MarketWorker):
    """Тестирование анализа конкретной пары"""
    symbol = "BTC/USDT"

    try:
        # Используем новый метод
        signal = await market_worker.analyze_single_pair(symbol)

        if signal:
            await message.answer(f"✅ Найден сигнал для {symbol}:\n"
                                 f"Side: {signal.side.value}\n"
                                 f"Confidence: {signal.confidence:.2f}\n"
                                 f"Quality: {signal.quality_rating}")
        else:
            await message.answer(f"❌ Нет сигнала для {symbol}")

    except Exception as e:
        await message.answer(f"⚠️ Ошибка: {str(e)}")


@router.message(Command("worker_status"), F.from_user.id.in_(config.admin_ids_list))
async def worker_status(message: Message, market_worker: MarketWorker):
    """Показать статус воркера"""
    status = market_worker.get_status()

    text = (
        f"📊 **Статус MarketWorker**\n"
        f"────────────────────\n"
        f"🔄 Статус: {'🟢 Работает' if status['is_running'] else '🔴 Остановлен'}\n"
        f"📈 Циклов выполнено: {status['cycles_completed']}\n"
        f"⏰ Последний анализ: {status['last_analysis_time'] or 'никогда'}\n"
        f"🎯 Активных сигналов: {status['active_signals']['total']}\n"
        f"📨 Уведомлений отправлено: {status['notification_stats']['total_sent']}\n"
        f"📊 Пар для анализа: {status['market_overview']['total_pairs']}\n"
        f"────────────────────\n"
        f"_Обновлено: {status['timestamp']}_"
    )

    await message.answer(text, parse_mode="Markdown")


@router.message(Command("scan_mode"), F.from_user.id.in_(config.admin_ids_list))
async def toggle_scan_mode(message: Message):
    """Показать текущий режим сканирования (НЕ ИЗМЕНЯТЬ!)"""
    current_mode = config.SCAN_ENTIRE_MARKET

    await message.answer(
        f"🔍 <b>Текущий режим сканирования</b>\n\n"
        f"<b>Режим:</b> {'Весь рынок' if current_mode else 'Только пары пользователей'}\n\n"
        f"<i>Чтобы изменить режим, нужно:</i>\n"
        f"1. Остановить бота (Ctrl+C)\n"
        f"2. Изменить SCAN_ENTIRE_MARKET в .env файле\n"
        f"3. Запустить бота заново\n\n"
        f"<i>Текущие настройки:</i>\n"
        f"• MAX_MARKET_PAIRS: {config.MAX_MARKET_PAIRS}\n"
        f"• MIN_VOLUME_USDT: ${config.MIN_VOLUME_USDT:,.0f}",
        parse_mode="HTML"
    )


# Список анализируемых пар
@router.message(Command("pairs_list"), F.from_user.id.in_(config.admin_ids_list))
async def pairs_list(message: Message, market_worker: MarketWorker):
    """Показать список анализируемых пар"""
    try:
        symbols = await market_worker.signal_analyzer.get_symbols_to_analyze()

        text = f"📊 **Анализируемые пары:** {len(symbols)}\n\n"

        # Группируем по 5 пар в строку для компактности
        for i in range(0, len(symbols), 5):
            chunk = symbols[i:i + 5]
            text += " ".join([f"`{s}`" for s in chunk]) + "\n"

        await message.answer(text, parse_mode="Markdown")

    except Exception as e:
        await message.answer(f"❌ Ошибка: {str(e)}")


@router.message(Command("scan_settings"), F.from_user.id.in_(config.admin_ids_list))
async def show_scan_settings(message: Message, market_worker: MarketWorker):
    """Показать текущие настройки сканирования"""
    try:
        symbols = await market_worker.signal_analyzer.get_symbols_to_analyze(force_refresh=True)

        text = (
            f"📊 <b>ТЕКУЩИЕ НАСТРОЙКИ СКАНИРОВАНИЯ</b>\n"
            f"────────────────────────────\n"
            f"<b>Режим:</b> {'Весь рынок' if config.SCAN_ENTIRE_MARKET else 'Только пары пользователей'}\n"
            f"<b>Всего пар для анализа:</b> {len(symbols)}\n"
            f"<b>MAX_MARKET_PAIRS:</b> {config.MAX_MARKET_PAIRS}\n"
            f"<b>MIN_VOLUME_USDT:</b> ${config.MIN_VOLUME_USDT:,.0f}\n"
            f"<b>INTERVAL:</b> {config.MARKET_ANALYSIS_INTERVAL} сек\n"
            f"────────────────────────────\n"
        )

        # Показываем первые 10 пар
        if symbols:
            text += "\n<b>Первые 10 пар:</b>\n"
            for i, symbol in enumerate(symbols[:10], 1):
                text += f"{i}. {symbol}\n"

        await message.answer(text, parse_mode="HTML")

    except Exception as e:
        await message.answer(f"❌ Ошибка: {str(e)}")


# --- ВЫДАЧА ПРЕМИУМА ---

@router.message(Command("give_premium"), F.from_user.id.in_(config.admin_ids_list))
async def give_premium_cmd(message: Message):
    try:
        # Разбиваем команду "/give_premium 12345" на части
        parts = message.text.split()
        if len(parts) < 2:
            return await message.answer("⚠️ Формат: `/give_premium 12345678` (ID пользователя)")

        user_id = int(parts[1])
        await set_user_premium(user_id)

        await message.answer(f"💎 **Premium успешно выдан!**\n👤 ID: `{user_id}`")

        # Опционально: уведомляем пользователя
        try:
            await message.bot.send_message(
                user_id,
                "🎉 Поздравляем! Администратор выдал вам **PREMIUM статус**."
            )
        except Exception as e:
            logging.error(f"Ошибка отправки уведомления {user_id}: {e}")
            pass

    except ValueError:
        await message.answer("❌ Ошибка: ID должен быть числом.")
    except Exception as e:
        logging.error(f"Ошибка в give_premium: {e}")
        await message.answer("❌ Произошла ошибка при выдаче Premium.")


# --- БАНЫ ---
@router.message(Command("ban"), F.from_user.id.in_(config.admin_ids_list))
async def ban_user_cmd(message: Message):
    try:
        parts = message.text.split()
        if len(parts) < 2:
            return await message.answer("⚠️ Формат: `/ban 12345678`")

        user_id = int(parts[1])
        await set_user_ban(user_id, True)
        await message.answer(f"🚫 Пользователь `{user_id}` заблокирован.")
    except Exception as e:
        await message.answer(f"❌ Ошибка: {e}")


@router.message(Command("unban"), F.from_user.id.in_(config.admin_ids_list))
async def unban_user_cmd(message: Message):
    try:
        parts = message.text.split()
        if len(parts) < 2:
            return await message.answer("⚠️ Формат: `/unban 12345678`")

        user_id = int(parts[1])
        await set_user_ban(user_id, False)
        await message.answer(f"✅ Пользователь `{user_id}` разблокирован.")
    except Exception as e:
        await message.answer(f"❌ Ошибка: {e}")