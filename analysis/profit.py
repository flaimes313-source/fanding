# analysis/profit.py
from typing import Dict, Any, Optional, List
from datetime import datetime, timedelta
import math
from config import Config
from logger import setup_logger

logger = setup_logger(__name__)

class ProfitAnalyzer:
    """
    Класс для детального анализа прибыльности сделок
    Учитывает все комиссии, проскальзывание, и другие факторы
    """
    
    def __init__(self, config: Config):
        self.config = config
        
    def calculate_net_profit(self, 
                            symbol: str,
                            funding_rate: float,
                            capital: float,
                            spot_price: float,
                            futures_price: float,
                            fees: Dict[str, float],
                            slippage: float = 0,
                            leverage: int = 1) -> Dict[str, Any]:
        """
        Полный расчет чистой прибыли с учетом всех факторов
        
        Args:
            symbol: Символ монеты
            funding_rate: Текущий funding rate
            capital: Капитал для сделки
            spot_price: Цена на спотовом рынке
            futures_price: Цена на фьючерсном рынке
            fees: Словарь с комиссиями
            slippage: Проскальзывание (в процентах)
            leverage: Кредитное плечо
            
        Returns:
            Детальный расчет прибыли
        """
        
        # 1. Расчет базовой прибыли от funding
        gross_funding_profit = capital * funding_rate * leverage
        
        # 2. Корректировка на проскальзывание
        slippage_cost = capital * slippage * 2  # Вход и выход
        
        # 3. Общая сумма комиссий
        total_fees = sum(fees.values())
        
        # 4. Чистая прибыль
        net_profit = gross_funding_profit - total_fees - slippage_cost
        
        # 5. Дополнительные метрики
        profit_percentage = (net_profit / capital) * 100
        
        # 6. Годовая доходность (APR)
        # Funding происходит каждые 8 часов
        daily_profit = net_profit * 3  # 3 funding в день
        apr = (daily_profit * 365) / capital * 100 if capital > 0 else 0
        
        # 7. Рентабельность (ROI)
        roi = (net_profit / total_fees * 100) if total_fees > 0 else 0
        
        # 8. Коэффициент прибыльности
        profit_factor = gross_funding_profit / (total_fees + slippage_cost) if (total_fees + slippage_cost) > 0 else 0
        
        # 9. Точка безубыточности
        break_even_funding_rate = (total_fees + slippage_cost) / (capital * leverage) if capital > 0 else 0
        
        return {
            'gross_funding_profit': gross_funding_profit,
            'total_fees': total_fees,
            'slippage_cost': slippage_cost,
            'net_profit': net_profit,
            'profit_percentage': profit_percentage,
            'apr': apr,
            'roi': roi,
            'profit_factor': profit_factor,
            'break_even_funding_rate': break_even_funding_rate,
            'is_profitable': net_profit > 0,
            'net_profit_after_leverage': net_profit * leverage if leverage > 1 else net_profit
        }
        
    def calculate_position_profit(self,
                                 entry_price: float,
                                 exit_price: float,
                                 position_size: float,
                                 side: str = 'long',
                                 fees: Dict[str, float] = None) -> Dict[str, Any]:
        """
        Расчет прибыли по позиции
        
        Args:
            entry_price: Цена входа
            exit_price: Цена выхода
            position_size: Размер позиции
            side: Направление (long/short)
            fees: Комиссии
            
        Returns:
            Детальный расчет прибыли по позиции
        """
        
        if side == 'long':
            gross_profit = (exit_price - entry_price) * position_size
        else:  # short
            gross_profit = (entry_price - exit_price) * position_size
            
        total_fees = sum(fees.values()) if fees else 0
        net_profit = gross_profit - total_fees
        
        return {
            'gross_profit': gross_profit,
            'total_fees': total_fees,
            'net_profit': net_profit,
            'return_percentage': (net_profit / (entry_price * position_size)) * 100 if entry_price > 0 else 0,
            'is_profitable': net_profit > 0
        }
        
    def calculate_arbitrage_profit(self,
                                  spot_price: float,
                                  futures_price: float,
                                  funding_rate: float,
                                  capital: float,
                                  fees: Dict[str, float]) -> Dict[str, Any]:
        """
        Расчет прибыли от арбитража (спот + фьючерс)
        
        Args:
            spot_price: Цена на споте
            futures_price: Цена на фьючерсе
            funding_rate: Ставка funding
            capital: Капитал
            fees: Комиссии
            
        Returns:
            Детальный расчет арбитражной прибыли
        """
        
        # 1. Покупка на споте
        spot_amount = capital / spot_price if spot_price > 0 else 0
        
        # 2. Продажа на фьючерсе
        futures_amount = capital / futures_price if futures_price > 0 else 0
        
        # 3. Прибыль от спреда
        spread_profit = (futures_price - spot_price) * min(spot_amount, futures_amount)
        
        # 4. Прибыль от funding
        funding_profit = capital * funding_rate
        
        # 5. Общая прибыль
        gross_profit = spread_profit + funding_profit
        
        # 6. Комиссии
        total_fees = sum(fees.values())
        
        # 7. Чистая прибыль
        net_profit = gross_profit - total_fees
        
        return {
            'spot_amount': spot_amount,
            'futures_amount': futures_amount,
            'spread_profit': spread_profit,
            'funding_profit': funding_profit,
            'gross_profit': gross_profit,
            'total_fees': total_fees,
            'net_profit': net_profit,
            'return_percentage': (net_profit / capital) * 100 if capital > 0 else 0
        }
        
    def calculate_compound_profit(self,
                                 initial_capital: float,
                                 trades: List[Dict[str, Any]],
                                 reinvest: bool = True) -> Dict[str, Any]:
        """
        Расчет сложного процента при реинвестировании
        
        Args:
            initial_capital: Начальный капитал
            trades: Список сделок
            reinvest: Реинвестировать прибыль
            
        Returns:
            Расчет с сложным процентом
        """
        
        capital = initial_capital
        total_profit = 0
        trade_results = []
        
        for trade in trades:
            if reinvest:
                # Реинвестируем весь капитал
                trade_capital = capital
            else:
                # Инвестируем только начальный капитал
                trade_capital = initial_capital
                
            # Рассчитываем прибыль по сделке
            profit = trade_capital * trade.get('return_percentage', 0) / 100
            
            if reinvest:
                capital += profit
                
            total_profit += profit
            trade_results.append({
                'capital': trade_capital,
                'profit': profit,
                'return_percentage': (profit / trade_capital) * 100 if trade_capital > 0 else 0
            })
            
        final_capital = capital if reinvest else initial_capital + total_profit
        total_return = ((final_capital - initial_capital) / initial_capital) * 100 if initial_capital > 0 else 0
        
        return {
            'initial_capital': initial_capital,
            'final_capital': final_capital,
            'total_profit': total_profit,
            'total_return_percentage': total_return,
            'trades_count': len(trades),
            'average_profit_per_trade': total_profit / len(trades) if trades else 0,
            'trade_results': trade_results
        }
        
    def calculate_risk_adjusted_return(self,
                                      returns: List[float],
                                      risk_free_rate: float = 0.02) -> Dict[str, Any]:
        """
        Расчет доходности с учетом риска
        
        Args:
            returns: Список доходностей
            risk_free_rate: Безрисковая ставка
            
        Returns:
            Показатели доходности с учетом риска
        """
        
        if not returns:
            return {
                'sharpe_ratio': 0,
                'sortino_ratio': 0,
                'calmar_ratio': 0,
                'max_drawdown': 0
            }
            
        import numpy as np
        
        returns_array = np.array(returns)
        mean_return = np.mean(returns_array)
        std_return = np.std(returns_array)
        
        # Коэффициент Шарпа
        sharpe_ratio = (mean_return - risk_free_rate) / std_return if std_return > 0 else 0
        
        # Коэффициент Сортино (использует только негативные отклонения)
        negative_returns = returns_array[returns_array < 0]
        downside_deviation = np.std(negative_returns) if len(negative_returns) > 0 else std_return
        sortino_ratio = (mean_return - risk_free_rate) / downside_deviation if downside_deviation > 0 else 0
        
        # Максимальная просадка
        cumulative = np.cumprod(1 + returns_array)
        running_max = np.maximum.accumulate(cumulative)
        drawdown = (cumulative - running_max) / running_max
        max_drawdown = np.min(drawdown)
        
        # Коэффициент Калмара
        calmar_ratio = mean_return / abs(max_drawdown) if max_drawdown != 0 else 0
        
        return {
            'sharpe_ratio': sharpe_ratio,
            'sortino_ratio': sortino_ratio,
            'calmar_ratio': calmar_ratio,
            'max_drawdown': max_drawdown * 100,  # в процентах
            'volatility': std_return * 100  # в процентах
        }
        
    def calculate_tax_impact(self,
                            net_profit: float,
                            tax_rate: float = 0.15) -> Dict[str, Any]:
        """
        Расчет влияния налогов
        
        Args:
            net_profit: Чистая прибыль до налогов
            tax_rate: Налоговая ставка
            
        Returns:
            Расчет с учетом налогов
        """
        
        tax_amount = net_profit * tax_rate if net_profit > 0 else 0
        profit_after_tax = net_profit - tax_amount
        
        return {
            'gross_profit': net_profit,
            'tax_rate': tax_rate,
            'tax_amount': tax_amount,
            'profit_after_tax': profit_after_tax,
            'tax_efficiency': (profit_after_tax / net_profit) * 100 if net_profit != 0 else 0
        }
        
    def get_profit_metrics_summary(self,
                                  signal_data: Dict[str, Any]) -> Dict[str, Any]:
        """
        Получение сводки всех метрик прибыли для сигнала
        
        Args:
            signal_data: Данные сигнала
            
        Returns:
            Сводка всех метрик
        """
        
        return {
            'symbol': signal_data.get('symbol'),
            'timestamp': signal_data.get('timestamp'),
            'funding_rate': signal_data.get('funding_rate', 0) * 100,  # в процентах
            
            'gross_profit': signal_data.get('gross_profit', 0),
            'total_fees': signal_data.get('total_fees', 0),
            'slippage_cost': signal_data.get('slippage_cost', 0),
            'net_profit': signal_data.get('net_profit', 0),
            
            'profit_percentage': signal_data.get('profit_percentage', 0),
            'apr': signal_data.get('apr', 0),
            'roi': signal_data.get('roi', 0),
            'profit_factor': signal_data.get('profit_factor', 0),
            
            'is_profitable': signal_data.get('is_profitable', False),
            'score': signal_data.get('score', 0),
            'recommendation': signal_data.get('recommendation', '')
        }
        
    def compare_signals(self,
                        signals: List[Dict[str, Any]]) -> Dict[str, Any]:
        """
        Сравнение нескольких сигналов по прибыльности
        
        Args:
            signals: Список сигналов
            
        Returns:
            Сравнительный анализ
        """
        
        if not signals:
            return {}
            
        # Сортировка по чистой прибыли
        sorted_by_profit = sorted(signals, 
                                 key=lambda x: x.get('net_profit', 0), 
                                 reverse=True)
        
        # Сортировка по APR
        sorted_by_apr = sorted(signals, 
                              key=lambda x: x.get('apr', 0), 
                              reverse=True)
        
        # Сортировка по рейтингу
        sorted_by_score = sorted(signals, 
                                key=lambda x: x.get('score', 0), 
                                reverse=True)
        
        # Статистика по сигналам
        profits = [s.get('net_profit', 0) for s in signals]
        avg_profit = sum(profits) / len(profits) if profits else 0
        max_profit = max(profits) if profits else 0
        min_profit = min(profits) if profits else 0
        
        return {
            'total_signals': len(signals),
            'average_profit': avg_profit,
            'max_profit': max_profit,
            'min_profit': min_profit,
            'best_by_profit': sorted_by_profit[0] if sorted_by_profit else None,
            'best_by_apr': sorted_by_apr[0] if sorted_by_apr else None,
            'best_by_score': sorted_by_score[0] if sorted_by_score else None,
            'ranking': [
                {
                    'rank': i + 1,
                    'symbol': s.get('symbol'),
                    'net_profit': s.get('net_profit', 0),
                    'score': s.get('score', 0)
                }
                for i, s in enumerate(sorted_by_profit[:5])
            ]
        }