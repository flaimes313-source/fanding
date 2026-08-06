# config.py
import os
from dataclasses import dataclass
from dotenv import load_dotenv

load_dotenv()

@dataclass
class Config:
    """Конфигурация бота - ОБНОВЛЕННАЯ ВЕРСИЯ"""
    
    # Telegram настройки
    TELEGRAM_BOT_TOKEN: str = os.getenv("TELEGRAM_BOT_TOKEN", "")
    TELEGRAM_CHAT_ID: str = os.getenv("TELEGRAM_CHAT_ID", "")
    
    # Основные настройки сканирования
    SCAN_INTERVAL: int = int(os.getenv("SCAN_INTERVAL", "30"))
    SEARCH_WINDOW: int = 90  # ← ИЗМЕНЕНО: 90 минут (было 30)
    TOP_SIGNALS: int = int(os.getenv("TOP_SIGNALS", "5"))
    
    # Финансовые настройки
    CAPITAL: float = float(os.getenv("CAPITAL", "5000"))
    
    # Фильтры (ОБНОВЛЕНЫ)
    MIN_FUNDING: float = 0.00025  # ← ДОБАВЛЕНО: 0.025% (было 0.0005)
    MIN_NET_PROFIT: float = 5.0   # ← ДОБАВЛЕНО: $5 (было $10)
    MIN_VOLUME: float = 1_500_000  # ← ИЗМЕНЕНО: 1.5 млн (было 3 млн)
    MIN_OI: float = 2_000_000     # ← ДОБАВЛЕНО: 2 млн (было 5 млн)
    MAX_SPREAD: float = 0.0025    # ← ИЗМЕНЕНО: 0.25% (было 0.15%)
    MAX_SLIPPAGE: float = 0.002   # ← ИЗМЕНЕНО: 0.2% (было 0.1%)
    ALERT_BEFORE: int = 90        # ← ДОБАВЛЕНО: 90 минут
    
    # OI веса
    OI_WEIGHTS = {
        200_000_000: 100,
        50_000_000: 80,
        20_000_000: 60,
        10_000_000: 40,
        5_000_000: 30,
        2_000_000: 20,
    }
    
    # Комиссии
    SPOT_TAKER_FEE: float = float(os.getenv("SPOT_TAKER_FEE", "0.001"))
    FUTURES_TAKER_FEE: float = float(os.getenv("FUTURES_TAKER_FEE", "0.0006"))
    
    # База данных
    DB_PATH: str = os.getenv("DB_PATH", "data/funding_bot.db")
    LOG_LEVEL: str = os.getenv("LOG_LEVEL", "INFO")
    
    @classmethod
    def load(cls) -> 'Config':
        return cls()