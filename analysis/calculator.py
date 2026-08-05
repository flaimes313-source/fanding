# analysis/calculator.py
from typing import Dict, Any, Optional
from config import Config
from logger import setup_logger

logger = setup_logger(__name__)

class ProfitCalculator:
    """Калькулятор прибыли от funding rate стратегии"""
    
    def __init__(self, config: Config):
        self.config = config
        
    def calculate_funding_profit(self, 
                                 symbol: str, 
                                 funding_rate: float, 
                                 capital: float,
                                 fees: Dict[str, float]) -> Dict[str, Any]:
        """
        Расчет прибыли от funding rate
        
        Args:
            symbol: Символ монеты
            funding_rate: Текущий funding rate
            capital: Капитал для сделки
            fees: Словарь с комиссиями
            
        Returns:
            Словарь с расчетами прибыли
        """
        # Валовая прибыль от funding
        gross_profit = capital * funding_rate
        
        # Общая сумма комиссий
        total_fees = sum(fees.values())
        
        # Чистая прибыль
        net_profit = gross_profit - total_fees
        
        # Расчет APR
        # Funding происходит каждые 8 часов, 3 раза в день
        daily_profit = net_profit * 3
        apr = (daily_profit * 365) / capital * 100 if capital > 0 else 0
        
        # Доходность в процентах
        return_percentage = (net_profit / capital) * 100 if capital > 0 else 0
        
        # Рентабельность (отношение чистой прибыли к комиссиям)
        efficiency = (net_profit / total_fees * 100) if total_fees > 0 else 0
        
        return {
            'gross_profit': gross_profit,
            'total_fees': total_fees,
            'net_profit': net_profit,
            'apr': apr,
            'return_percentage': return_percentage,
            'efficiency': efficiency,
            'is_profitable': net_profit > 0,
            'profit_factor': (gross_profit / total_fees) if total_fees > 0 else 0
        }
        
    def calculate_annualized_return(self, 
                                    net_profit: float, 
                                    capital: float,
                                    holding_time_hours: float) -> float:
        """
        Расчет годовой доходности с учетом времени удержания
        
        Args:
            net_profit: Чистая прибыль
            capital: Инвестированный капитал
            holding_time_hours: Время удержания в часах
            
        Returns:
            Годовая доходность в процентах
        """
        if capital == 0 or holding_time_hours == 0:
            return 0
            
        # Количество периодов в году (365 дней * 24 часа)
        periods_per_year = 365 * 24 / holding_time_hours
        annual_return = (net_profit / capital) * periods_per_year * 100
        
        return annual_return
        
    def calculate_sharpe_ratio(self, 
                               returns: list, 
                               risk_free_rate: float = 0.02) -> float:
        """
        Расчет коэффициента Шарпа
        
        Args:
            returns: Список доходностей
            risk_free_rate: Безрисковая ставка (по умолчанию 2%)
            
        Returns:
            Коэффициент Шарпа
        """
        if not returns:
            return 0
            
        import numpy as np
        
        returns_array = np.array(returns)
        mean_return = np.mean(returns_array)
        std_return = np.std(returns_array)
        
        if std_return == 0:
            return 0
            
        sharpe = (mean_return - risk_free_rate) / std_return
        return sharpe
        
    def calculate_position_size(self, 
                               capital: float,
                               risk_per_trade: float = 0.01,
                               stop_loss: float = 0.05) -> float:
        """
        Расчет размера позиции на основе риска
        
        Args:
            capital: Общий капитал
            risk_per_trade: Риск на сделку в процентах (по умолчанию 1%)
            stop_loss: Стоп-лосс в процентах (по умолчанию 5%)
            
        Returns:
            Размер позиции
        """
        risk_amount = capital * risk_per_trade
        position_size = risk_amount / stop_loss
        
        return min(position_size, capital)