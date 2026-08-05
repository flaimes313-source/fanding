# analysis/fees.py
from typing import Dict, Any
from config import Config
from logger import setup_logger

logger = setup_logger(__name__)

class FeeCalculator:
    """Калькулятор комиссий для торговых операций"""
    
    def __init__(self, config: Config):
        self.config = config
        
    def calculate_all_fees(self, symbol: str, capital: float = None) -> Dict[str, float]:
        """
        Расчет всех комиссий для сделки
        
        Args:
            symbol: Символ монеты
            capital: Капитал (если не указан, используется из конфига)
            
        Returns:
            Словарь с комиссиями
        """
        if capital is None:
            capital = self.config.CAPITAL
            
        fees = {
            'spot_buy': capital * self.config.SPOT_TAKER_FEE,
            'futures_sell': capital * self.config.FUTURES_TAKER_FEE,
            'spot_sell': capital * self.config.SPOT_TAKER_FEE,
            'futures_buy': capital * self.config.FUTURES_TAKER_FEE,
            'funding_fee': 0  # Изначально 0, будет добавлен отдельно
        }
        
        # Проверка на минимальные комиссии Bybit
        # Минимальная комиссия на Bybit - 0.0001 USDT
        for key in fees:
            if fees[key] < 0.0001 and fees[key] > 0:
                fees[key] = 0.0001
                
        return fees
        
    def get_total_fees(self, fees: Dict[str, float]) -> float:
        """Получение общей суммы комиссий"""
        return sum(fees.values())
        
    def get_fee_breakdown(self, fees: Dict[str, float]) -> str:
        """Формирование строки с разбивкой комиссий"""
        breakdown = []
        for key, value in fees.items():
            if key == 'funding_fee':
                continue
            label = {
                'spot_buy': 'Spot Buy',
                'futures_sell': 'Futures Sell',
                'spot_sell': 'Spot Sell',
                'futures_buy': 'Futures Buy'
            }.get(key, key)
            breakdown.append(f"{label}: ${value:.2f}")
            
        return '\n  • '.join([''] + breakdown)
        
    def calculate_funding_fee(self, 
                             position_size: float, 
                             funding_rate: float) -> float:
        """
        Расчет комиссии за funding
        
        Args:
            position_size: Размер позиции
            funding_rate: Ставка funding
            
        Returns:
            Сумма комиссии funding
        """
        return position_size * funding_rate
        
    def calculate_total_trading_cost(self, 
                                    capital: float,
                                    funding_rate: float) -> Dict[str, Any]:
        """
        Расчет полной стоимости сделки
        
        Args:
            capital: Капитал
            funding_rate: Ставка funding
            
        Returns:
            Словарь с полной стоимостью
        """
        # Базовые комиссии
        base_fees = self.calculate_all_fees('', capital)
        
        # Комиссия funding
        funding_fee = self.calculate_funding_fee(capital, funding_rate)
        
        # Добавляем funding
        base_fees['funding_fee'] = funding_fee
        
        total_fees = self.get_total_fees(base_fees)
        
        return {
            'fees': base_fees,
            'total_fees': total_fees,
            'net_return': capital + funding_rate - total_fees
        }