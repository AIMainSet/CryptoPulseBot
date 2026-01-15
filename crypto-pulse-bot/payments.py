from aiocryptopay import AioCryptoPay, Networks
from config import get_config
from typing import Optional, Tuple

# Получаем конфиг
config = get_config()

# Создаем объект crypto только если токен существует
crypto: Optional[AioCryptoPay] = None
if config.CRYPTOBOT_TOKEN:
    crypto = AioCryptoPay(
        token=config.CRYPTOBOT_TOKEN,
        network=Networks.TEST_NET
    )
else:
    print("⚠️ CRYPTOBOT_TOKEN не установлен. Оплата отключена.")


async def create_invoice(amount: float, user_id: int) -> Tuple[str, str]:
    """
    Создает счет для оплаты.
    Возвращает (url для оплаты, invoice_id)
    """
    if crypto is None:
        raise ValueError("CryptoBot токен не установлен. Проверьте CRYPTOBOT_TOKEN в .env")

    try:
        # Создаем счет. В description можно передать ID юзера для учета
        invoice = await crypto.create_invoice(
            asset='USDT',
            amount=amount,
            payload=str(user_id)  # Скрытые данные, которые вернутся после оплаты
        )
        return invoice.bot_invoice_url, invoice.invoice_id
    except Exception as e:
        raise Exception(f"Ошибка создания инвойса: {e}")


async def check_invoice_status(invoice_id: int) -> bool:
    """
    Проверяет статус инвойса.
    Возвращает True если оплачен, False если нет или ошибка.
    """
    if crypto is None:
        raise ValueError("CryptoBot токен не установлен")

    try:
        # Запрашиваем данные о счете по его ID
        invoices = await crypto.get_invoices(invoice_ids=invoice_id)
        if invoices:
            # Если статус 'paid', значит деньги пришли
            return invoices.status == 'paid'
        return False
    except Exception as e:
        print(f"Ошибка проверки статуса инвойса {invoice_id}: {e}")
        return False