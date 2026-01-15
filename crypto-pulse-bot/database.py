from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column
from datetime import datetime, timedelta
from models.trade_signal import TradeSignal
from typing import Optional
from sqlalchemy import select, String, BigInteger, DateTime, Float, func, Boolean, Integer, ForeignKey, update, JSON, Index

class Base(DeclarativeBase):
    pass

class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(BigInteger, unique=True)  # ID из Телеграм
    username: Mapped[Optional[str]] = mapped_column(String(100))
    status: Mapped[str] = mapped_column(String(20), default="FREE")  # FREE, PREMIUM
    subscribed_until: Mapped[Optional[datetime]] = mapped_column(DateTime)
    selected_pairs: Mapped[str] = mapped_column(String, default="BTC/USDT,ETH/USDT")  # Храним через запятую
    daily_risk_limit: Mapped[float] = mapped_column(Float, default=2.0)  # 2% дневного лимита
    daily_risk_used: Mapped[float] = mapped_column(Float, default=0.0)
    max_open_positions: Mapped[int] = mapped_column(Integer, default=5)
    risk_reset_time: Mapped[Optional[datetime]] = mapped_column(DateTime)
    deposit: Mapped[float] = mapped_column(Float, default=1000.0)
    risk_per_trade: Mapped[float] = mapped_column(Float, default=1.0)  # в процентах
    is_banned: Mapped[bool] = mapped_column(Boolean, default=False)

class BacktestResult(Base):
    __tablename__ = "backtest_results"

    id: Mapped[int] = mapped_column(primary_key=True)
    symbol: Mapped[str] = mapped_column(String(20))
    metric_name: Mapped[str] = mapped_column(String(50))
    metric_value: Mapped[str] = mapped_column(String(100))  # Храним как строку
    test_date: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)

class SignalHistory(Base):
    __tablename__ = "signals_history"

    id: Mapped[int] = mapped_column(primary_key=True)
    symbol: Mapped[str] = mapped_column(String(20))
    side: Mapped[str] = mapped_column(String(10))  # buy/sell
    entry_price: Mapped[float] = mapped_column(Float)
    # Цели тейк-профита
    tp1: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    tp2: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    tp3: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    # Стоп-лосс
    sl: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    exit_price: Mapped[Optional[float]] = mapped_column(Float)
    status: Mapped[str] = mapped_column(String(20), default="OPEN")  # OPEN, TP, SL
    profit_pct: Mapped[Optional[float]] = mapped_column(Float)
    timestamp: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)

    user_id: Mapped[int] = mapped_column(Integer, ForeignKey('users.id'), nullable=True)

class MLMarketSnapshot(Base):
    __tablename__ = "ml_market_snapshots"

    id: Mapped[int] = mapped_column(primary_key=True)
    # Связь с существующей таблицей сигналов
    signal_id: Mapped[Optional[int]] = mapped_column(ForeignKey('signals_history.id'), nullable=True)
    symbol: Mapped[str] = mapped_column(String(20))
    timestamp: Mapped[datetime] = mapped_column(default=datetime.now)
    __table_args__ = (Index('idx_symbol_timestamp', 'symbol', 'timestamp'),)

    # 1. Технические индикаторы (пример)
    price: Mapped[float] = mapped_column(Float)
    rsi: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    macd: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    macd_signal: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    bollinger_upper: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    bollinger_lower: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    atr: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    volume: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    volume_ma_ratio: Mapped[Optional[float]] = mapped_column(Float, nullable=True)

    # 2. Мультитаймфрейм-анализ (храним как JSON)
    mtf_analysis: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)

    # 3. Итоговая метка для обучения
    outcome: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    outcome_price: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    outcome_percentage: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    outcome_timestamp: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)

class Invoice(Base):
    __tablename__ = "invoices"

    id: Mapped[int] = mapped_column(primary_key=True)
    invoice_id: Mapped[str] = mapped_column(String(100), unique=True)
    user_id: Mapped[int] = mapped_column(ForeignKey('users.id'))
    amount: Mapped[float] = mapped_column(Float)
    asset: Mapped[str] = mapped_column(String(10), default='USDT')
    status: Mapped[str] = mapped_column(String(20), default='PENDING')  # PENDING, PAID, EXPIRED
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)
    paid_at: Mapped[Optional[datetime]] = mapped_column(DateTime)


class Payment(Base):
    __tablename__ = "payments"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey('users.id'))
    amount: Mapped[float] = mapped_column(Float)
    tariff: Mapped[str] = mapped_column(String(20))  # PREMIUM, VIP
    status: Mapped[str] = mapped_column(String(20), default='COMPLETED')
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)

# Создаем движок (SQLite — просто и надежно для начала)
engine = create_async_engine("sqlite+aiosqlite:///database.db")
async_session = async_sessionmaker(engine, expire_on_commit=False)


async def check_and_expire_subscriptions():
    """Сбрасывает статус PREMIUM, если срок подписки истек"""
    async with async_session() as session:
        now = datetime.now()

        # Находим всех, у кого статус PREMIUM, но дата окончания уже прошла
        stmt = select(User).where(
            User.status == "PREMIUM",
            User.subscribed_until < now
        )
        result = await session.execute(stmt)
        expired_users = result.scalars().all()

        expired_ids = []
        for user in expired_users:
            expired_ids.append(user.user_id)
            user.status = "FREE"
            # Опционально: можно очистить дату, чтобы не смущала
            user.subscribed_until = None

        await session.commit()
        return expired_ids  # Возвращаем список ID, чтобы уведомить их

# Функция для закрытия сигнала в базе
async def close_signal_in_db(symbol: str, exit_price: float, status: str):
    async with async_session() as session:
        # Ищем последний открытый сигнал по этой паре
        stmt = select(SignalHistory).where(
            SignalHistory.symbol == symbol,
            SignalHistory.status == "OPEN"
        ).order_by(SignalHistory.timestamp.desc())

        result = await session.execute(stmt)
        sig = result.scalar_one_or_none()

        if sig:
            sig.exit_price = float(exit_price)
            sig.status = status

            entry = float(sig.entry_price)
            exit_p = float(exit_price)

            if sig.side == "buy":
                sig.profit_pct = ((exit_p - entry) / entry) * 100
            else:
                sig.profit_pct = ((entry - exit_p) / entry) * 100
            await session.commit()


# Функция инициализации БД (создает файл и таблицы)
async def init_db():
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)


# --- Функции для работы с пользователем ---

async def get_or_create_user(user_id: int, username: str = None):
    async with async_session() as session:
        result = await session.execute(select(User).where(User.user_id == user_id))
        user = result.scalar_one_or_none()

        if not user:
            user = User(user_id=user_id, username=username)
            session.add(user)
            await session.commit()
            await session.refresh(user)
        return user


async def update_user_pairs(user_id: int, pairs_str: str):
    async with async_session() as session:
        result = await session.execute(select(User).where(User.user_id == user_id))
        user = result.scalar_one_or_none()
        if user:
            user.selected_pairs = pairs_str
            await session.commit()


async def set_user_premium(user_id: int):
    async with async_session() as session:
        # Устанавливаем дату окончания: текущее время + 30 дней
        expire_date = datetime.now() + timedelta(days=30)

        stmt = update(User).where(User.user_id == user_id).values(
            status="PREMIUM",
            subscribed_until=expire_date
        )
        await session.execute(stmt)
        await session.commit()


async def get_all_users():
    """Возвращает всех пользователей из базы для рассылки"""
    async with async_session() as session:
        result = await session.execute(select(User))
        return result.scalars().all()


async def get_total_users_count():
    """Возвращает общее количество пользователей"""
    async with async_session() as session:
        result = await session.execute(select(func.count(User.id)))
        return result.scalar() or 0


async def set_user_ban(user_id: int, status: bool):
    """Установить или снять бан"""
    async with async_session() as session:
        await session.execute(
            update(User).where(User.user_id == user_id).values(is_banned=status)
        )
        await session.commit()


async def is_user_banned(user_id: int) -> bool:
    """Проверить, забанен ли пользователь"""
    async with async_session() as session:
        result = await session.execute(select(User.is_banned).where(User.user_id == user_id))
        return result.scalar() or False

async def save_trade_signal(signal: TradeSignal, user_id: int = 0):
    """Сохраняет TradeSignal в базу данных"""
    async with async_session() as session:
        new_sig = SignalHistory(
            symbol=signal.symbol,
            side=signal.side.value,
            entry_price=signal.entry,
            tp1=signal.tp1,
            tp2=signal.tp2,
            tp3=signal.tp3,
            sl=signal.sl,
            status="OPEN",
            user_id=user_id,
            timestamp=signal.timestamp
        )
        session.add(new_sig)
        await session.commit()
        return new_sig.id


async def get_pending_invoices():
    """Получает все pending инвойсы"""
    async with async_session() as session:
        result = await session.execute(
            select(Invoice).where(Invoice.status == "PENDING")
        )
        return result.scalars().all()


async def update_invoice_status(invoice_id: str, status: str):
    """Обновляет статус инвойса"""
    async with async_session() as session:
        invoice = await session.execute(
            select(Invoice).where(Invoice.invoice_id == invoice_id)
        )
        invoice = invoice.scalar_one_or_none()

        if invoice:
            invoice.status = status
            if status == "PAID":
                invoice.paid_at = datetime.now()
            await session.commit()


async def create_invoice_record(invoice_id: str, user_id: int, amount: float, asset: str = 'USDT'):
    """Создает запись инвойса в БД"""
    async with async_session() as session:
        invoice = Invoice(
            invoice_id=invoice_id,
            user_id=user_id,
            amount=amount,
            asset=asset,
            status="PENDING"
        )
        session.add(invoice)
        await session.commit()
        return invoice


async def create_payment_record(user_id: int, amount: float, tariff: str):
    """Создает запись платежа в БД"""
    async with async_session() as session:
        payment = Payment(
            user_id=user_id,
            amount=amount,
            tariff=tariff,
            status="COMPLETED"
        )
        session.add(payment)
        await session.commit()
        return payment
