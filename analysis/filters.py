# analysis/filters.py
from typing import Dict, Any, List, Optional
from datetime import datetime, timedelta
from config import Config
from logger import setup_logger

logger = setup_logger(__name__)

class SignalFilter:
    """Фильтры для сигналов"""
    
    def __init__(self, config: Config):
        self.config = config
        self._history = {}
        
    def is_valid(self, signal: Dict[str, Any]) -> bool:
        """
        Проверка валидности сигнала по всем фильтрам
        
        Args:
            signal: Данные сигнала
            
        Returns:
            True если сигнал проходит все фильтры
        """
        try:
            # Проверяем минимальный funding
            if abs(signal.get('funding_rate', 0)) < self.config.MIN_FUNDING:
                logger.debug(f"❌ {signal.get('symbol')}: Funding слишком низкий")
                return False
                
            # Проверяем время до funding
            time_until = signal.get('time_until', 0)
            alert_before_seconds = self.config.ALERT_BEFORE * 60
            
            if time_until > alert_before_seconds or time_until < 60:
                logger.debug(f"❌ {signal.get('symbol')}: Время до funding не подходит")
                return False
                
            # Проверяем объем
            volume = signal.get('volume', 0)
            if volume < self.config.MIN_VOLUME:
                logger.debug(f"❌ {signal.get('symbol')}: Объем слишком мал")
                return False
                
            # Проверяем Open Interest
            oi = signal.get('open_interest', 0)
            if oi < self.config.MIN_OI:
                logger.debug(f"❌ {signal.get('symbol')}: OI слишком мал")
                return False
                
            # Проверяем спред
            spread = abs(signal.get('spread', 0))
            if spread > self.config.MAX_SPREAD:
                logger.debug(f"❌ {signal.get('symbol')}: Спред слишком большой")
                return False
                
            # Проверяем проскальзывание
            slippage = signal.get('slippage', 0)
            if slippage > self.config.MAX_SLIPPAGE:
                logger.debug(f"❌ {signal.get('symbol')}: Проскальзывание слишком большое")
                return False
                
            # Проверяем чистую прибыль
            net_profit = signal.get('net_profit', 0)
            if net_profit < self.config.MIN_NET_PROFIT:
                logger.debug(f"❌ {signal.get('symbol')}: Прибыль слишком мала")
                return False
                
            # Проверяем ликвидность (Volume/OI)
            if volume > 0 and oi > 0:
                liquidity_ratio = volume / oi
                if liquidity_ratio < 0.1:  # Volume/OI < 0.1 - низкая ликвидность
                    logger.debug(f"❌ {signal.get('symbol')}: Низкая ликвидность")
                    return False
                    
            # Проверяем, не дублируется ли сигнал
            if self._is_duplicate(signal):
                logger.debug(f"❌ {signal.get('symbol')}: Дублирующийся сигнал")
                return False
                
            return True
            
        except Exception as e:
            logger.error(f"Ошибка проверки фильтров для {signal.get('symbol', 'unknown')}: {e}")
            return False
            
    def _is_duplicate(self, signal: Dict[str, Any]) -> bool:
        """
        Проверка на дублирование сигнала
        
        Args:
            signal: Данные сигнала
            
        Returns:
            True если сигнал дублируется
        """
        symbol = signal.get('symbol')
        if not symbol:
            return False
            
        # Получаем историю для этого символа
        history = self._history.get(symbol, [])
        
        # Удаляем старые записи (старше 5 минут)
        now = datetime.now()
        history = [h for h in history if (now - h['time']).total_seconds() < 300]
        
        # Проверяем, не было ли похожего сигнала
        current_time = now
        for h in history:
            if abs((current_time - h['time']).total_seconds()) < 60:  # 1 минута
                if abs(h['funding_rate'] - signal.get('funding_rate', 0)) < 0.0001:
                    return True
                    
        # Добавляем текущий сигнал в историю
        history.append({
            'time': now,
            'funding_rate': signal.get('funding_rate', 0)
        })
        
        # Оставляем только последние 10 записей
        if len(history) > 10:
            history = history[-10:]
            
        self._history[symbol] = history
        
        return False
        
    def filter_blacklist(self, symbol: str) -> bool:
        """
        Проверка, не находится ли символ в черном списке
        
        Args:
            symbol: Символ монеты
            
        Returns:
            True если символ не в черном списке
        """
        # Здесь можно добавить черный список монет
        blacklist = [
            # Пример: 'BTCUSDT', 'ETHUSDT'
        ]
        
        return symbol not in blacklist
        
    def filter_whitelist(self, symbol: str) -> bool:
        """
        Проверка, находится ли символ в белом списке
        
        Args:
            symbol: Символ монеты
            
        Returns:
            True если символ в белом списке
        """
        # Если белый список пуст, пропускаем все
        whitelist = [
            # Пример: 'BTCUSDT', 'ETHUSDT'
        ]
        
        if not whitelist:
            return True
            
        return symbol in whitelist