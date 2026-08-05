# config.py
import os
from dataclasses import dataclass
from dotenv import load_dotenv

load_dotenv()

@dataclass
class Config:
    """Конфигурация бота"""
    
    # Telegram настройки
    TELEGRAM_BOT_TOKEN: str = os.getenv("TELEGRAM_BOT_TOKEN", "")
    TELEGRAM_CHAT_ID: str = os.getenv("TELEGRAM_CHAT_ID", "")
    
    # Основные настройки сканирования
    SCAN_INTERVAL: int = int(os.getenv("SCAN_INTERVAL", "30"))
    SEARCH_WINDOW: int = 30  # минут
    TOP_SIGNALS: int = int(os.getenv("TOP_SIGNALS", "5"))
    
    # Финансовые настройки
    CAPITAL: float = float(os.getenv("CAPITAL", "5000"))
    
    # Фильтры
    MIN_VOLUME: float = 3_000_000  # 3 млн USDT
    MAX_SPREAD: float = 0.0015  # 0.15%
    MAX_SLIPPAGE: float = 0.001  # 0.1%
    
    # OI веса
    OI_WEIGHTS = {
        200_000_000: 100,
        50_000_000: 80,
        20_000_000: 60,
        10_000_000: 40,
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