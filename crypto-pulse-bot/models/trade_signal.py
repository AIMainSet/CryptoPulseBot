# models/trade_signal.py
from enum import Enum
from datetime import datetime
from typing import Optional, Dict, Any
from pydantic import BaseModel, Field, ConfigDict


class SignalType(str, Enum):
    BUY = "BUY"
    SELL = "SELL"


class TradeSignal(BaseModel):
    """Единая модель торгового сигнала для всех модулей"""
    symbol: str
    side: SignalType
    entry: float
    sl: Optional[float] = None  # ✅ Опционально для совместимости с БД
    tp1: Optional[float] = None
    tp2: Optional[float] = None
    tp3: Optional[float] = None
    timestamp: datetime = Field(default_factory=datetime.now)
    confidence: Optional[float] = None
    quality_rating: Optional[str] = None
    quality_score: Optional[float] = None
    volume_24h: Optional[float] = None
    quality_report: Optional[Dict[str, Any]] = None
    timeframe_analysis: Optional[Dict[str, Any]] = None
    atr: Optional[float] = None
    rsi: Optional[float] = None
    signal_id: Optional[int] = None  # ✅ Добавляем ID для связи с БД

    # Для совместимости со старым кодом
    model_config = ConfigDict(
        from_attributes=True,
        arbitrary_types_allowed=True
    )

    def to_dict(self) -> Dict[str, Any]:
        """Конвертирует в словарь для БД"""
        return {
            'symbol': self.symbol,
            'side': self.side.value,
            'entry_price': self.entry,
            'tp1': self.tp1,
            'tp2': self.tp2,
            'tp3': self.tp3,
            'sl': self.sl,
            'quality_rating': self.quality_rating,
            'quality_score': self.quality_score,
            'timestamp': self.timestamp
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> 'TradeSignal':
        """Создает из словаря (например, из БД)"""
        # Конвертируем строку side в SignalType
        if 'side' in data and isinstance(data['side'], str):
            try:
                data['side'] = SignalType(data['side'].upper())
            except ValueError:
                data['side'] = SignalType.BUY  # fallback

        # Переименование полей для совместимости
        if 'entry_price' in data:
            data['entry'] = data.pop('entry_price')
        if 'stop_loss' in data:
            data['sl'] = data.pop('stop_loss')
        if 'take_profit_1' in data:
            data['tp1'] = data.pop('take_profit_1')
        if 'take_profit_2' in data:
            data['tp2'] = data.pop('take_profit_2')
        if 'take_profit_3' in data:
            data['tp3'] = data.pop('take_profit_3')

        # Обрабатываем NULL значения из БД
        for field in ['sl', 'tp1', 'tp2', 'tp3']:
            if field in data and data[field] is None:
                data[field] = None

        return cls(**data)

    @classmethod
    def from_signal_history(cls, db_signal) -> 'TradeSignal':
        """Создает TradeSignal из записи SignalHistory БД"""
        # Конвертируем строку side в SignalType
        side = None
        if db_signal.side:
            try:
                side = SignalType(db_signal.side.upper())
            except ValueError:
                side = SignalType.BUY

        return cls(
            symbol=db_signal.symbol,
            side=side,
            entry=db_signal.entry_price,
            sl=db_signal.sl,  # ✅ Может быть None
            tp1=db_signal.tp1,  # ✅ Может быть None
            tp2=db_signal.tp2,  # ✅ Может быть None
            tp3=db_signal.tp3,  # ✅ Может быть None
            timestamp=db_signal.timestamp,
            signal_id=db_signal.id  # ✅ Сохраняем ID из БД
        )