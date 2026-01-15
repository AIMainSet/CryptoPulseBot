"""
Файл с подсказками типов для IDE
"""
from typing import TYPE_CHECKING, List, Dict, Any, Optional

if TYPE_CHECKING:
    from models.trade_signal import TradeSignal
    from analytics.unified_analyzer import UnifiedAnalyzer
    from analytics.multi_timeframe_analyzer import MultiTimeframeAnalyzer
    from services.signal_quality import EnhancedSignalQualityRater
    from services.risk_manager import RiskManager
    from analytics.signal_tracker import SignalTracker
    from core.formatter import EnhancedSignalFormatter
    from core.chart_gen import create_signal_chart

    import ccxt.async_support as ccxt
    from aiogram import Bot