# analysis/filters.py
from typing import Dict, Any, List, Optional
from datetime import datetime, timedelta
from config import Config
from logger import setup_logger

logger = setup_logger(__name__)

class SignalFilter:
    """Фильтры для сигналов с логированием причин отказов"""
    
    def __init__(self, config: Config):
        self.config = config
        self._history = {}
        # Счетчики для статистики отказов
        self.reset_stats()
        
    def reset_stats(self):
        """Сброс статистики фильтрации"""
        self.stats = {
            'total': 0,
            'funding_positive': 0,
            'funding_min': 0,
            'time_window': 0,
            'volume_min': 0,
            'oi_min': 0,
            'profit_min': 0,
            'spread_max': 0,
            'slippage_max': 0,
            'duplicate': 0,
            'passed': 0
        }
        
    def get_stats(self) -> Dict[str, Any]:
        """Получение статистики фильтрации"""
        total = self.stats['total']
        if total == 0:
            return self.stats
            
        return {
            **self.stats,
            'pass_rate': (self.stats['passed'] / total * 100) if total > 0 else 0,
            'funding_positive_rate': (self.stats['funding_positive'] / total * 100) if total > 0 else 0,
        }
        
    def print_stats(self):
        """Вывод статистики фильтрации"""
        stats = self.get_stats()
        total = stats['total']
        
        if total == 0:
            logger.info("📊 Нет данных для фильтрации")
            return
            
        logger.info("=" * 50)
        logger.info("📊 СТАТИСТИКА ФИЛЬТРАЦИИ СИГНАЛОВ")
        logger.info("=" * 50)
        logger.info(f"Всего монет.............: {total}")
        logger.info(f"Funding > 0.............: {stats['funding_positive']}")
        logger.info(f"Funding >= min..........: {stats['funding_min']}")
        logger.info(f"По времени.............: {stats['time_window']}")
        logger.info(f"По объему..............: {stats['volume_min']}")
        logger.info(f"По OI..................: {stats['oi_min']}")
        logger.info(f"По прибыли.............: {stats['profit_min']}")
        logger.info(f"По спреду..............: {stats['spread_max']}")
        logger.info(f"По проскальзыванию.....: {stats['slippage_max']}")
        logger.info(f"Дубликаты..............: {stats['duplicate']}")
        logger.info("-" * 50)
        logger.info(f"ПРОШЛО ФИЛЬТРЫ.........: {stats['passed']}")
        logger.info(f"Процент прохождения....: {stats['pass_rate']:.1f}%")
        logger.info("=" * 50)
        
    def is_valid(self, signal: Dict[str, Any]) -> bool:
        """
        Проверка валидности сигнала по всем фильтрам с логированием
        
        Args:
            signal: Данные сигнала
            
        Returns:
            True если сигнал проходит все фильтры
        """
        self.stats['total'] += 1
        
        try:
            symbol = signal.get('symbol', 'unknown')
            
            # 1. Проверяем положительный funding
            funding_rate = signal.get('funding_rate', 0)
            if funding_rate <= 0:
                self.stats['funding_positive'] += 1
                logger.debug(f"❌ {symbol}: Funding не положительный ({funding_rate:.6f})")
                return False
                
            # 2. Проверяем минимальный funding
            if funding_rate < self.config.MIN_FUNDING:
                self.stats['funding_min'] += 1
                logger.debug(f"❌ {symbol}: Funding слишком мал ({funding_rate:.6f} < {self.config.MIN_FUNDING:.6f})")
                return False
                
            # 3. Проверяем время до funding
            time_until = signal.get('time_until', 0)
            alert_before_seconds = self.config.ALERT_BEFORE * 60
            if time_until > alert_before_seconds:
                self.stats['time_window'] += 1
                logger.debug(f"❌ {symbol}: Время до funding {time_until/60:.1f}мин > {self.config.ALERT_BEFORE}мин")
                return False
                
            # 4. Проверяем объем
            volume = signal.get('volume', 0)
            if volume < self.config.MIN_VOLUME:
                self.stats['volume_min'] += 1
                logger.debug(f"❌ {symbol}: Объем {volume:,.0f} < {self.config.MIN_VOLUME:,.0f}")
                return False
                
            # 5. Проверяем Open Interest
            oi = signal.get('open_interest', 0)
            if oi < self.config.MIN_OI:
                self.stats['oi_min'] += 1
                logger.debug(f"❌ {symbol}: OI {oi:,.0f} < {self.config.MIN_OI:,.0f}")
                return False
                
            # 6. Проверяем чистую прибыль
            net_profit = signal.get('net_profit', 0)
            if net_profit < self.config.MIN_NET_PROFIT:
                self.stats['profit_min'] += 1
                logger.debug(f"❌ {symbol}: Прибыль ${net_profit:.2f} < ${self.config.MIN_NET_PROFIT:.2f}")
                return False
                
            # 7. Проверяем спред
            spread = abs(signal.get('spread', 0))
            if spread > self.config.MAX_SPREAD:
                self.stats['spread_max'] += 1
                logger.debug(f"❌ {symbol}: Спред {spread*100:.3f}% > {self.config.MAX_SPREAD*100:.2f}%")
                return False
                
            # 8. Проверяем проскальзывание
            slippage = signal.get('slippage', 0)
            if slippage > self.config.MAX_SLIPPAGE:
                self.stats['slippage_max'] += 1
                logger.debug(f"❌ {symbol}: Проскальзывание {slippage*100:.3f}% > {self.config.MAX_SLIPPAGE*100:.2f}%")
                return False
                
            # 9. Проверяем на дубликат
            if self._is_duplicate(signal):
                self.stats['duplicate'] += 1
                logger.debug(f"❌ {symbol}: Дублирующийся сигнал")
                return False
                
            # Все проверки пройдены!
            self.stats['passed'] += 1
            logger.debug(f"✅ {symbol}: Прошел все фильтры")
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
            
        history = self._history.get(symbol, [])
        
        now = datetime.now()
        history = [h for h in history if (now - h['time']).total_seconds() < 300]
        
        current_time = now
        for h in history:
            if abs((current_time - h['time']).total_seconds()) < 60:
                if abs(h['funding_rate'] - signal.get('funding_rate', 0)) < 0.0001:
                    return True
                    
        history.append({
            'time': now,
            'funding_rate': signal.get('funding_rate', 0)
        })
        
        if len(history) > 10:
            history = history[-10:]
            
        self._history[symbol] = history
        return False
        
    def filter_blacklist(self, symbol: str) -> bool:
        """Проверка, не находится ли символ в черном списке"""
        blacklist = []
        return symbol not in blacklist
        
    def filter_whitelist(self, symbol: str) -> bool:
        """Проверка, находится ли символ в белом списке"""
        whitelist = []
        if not whitelist:
            return True
        return symbol in whitelist