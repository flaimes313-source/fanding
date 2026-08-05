# storage/history.py
from typing import Dict, Any, List, Optional
from datetime import datetime, timedelta
import json
import pandas as pd
from database import Database
from logger import setup_logger

logger = setup_logger(__name__)

class HistoryManager:
    """
    Класс для управления историей сигналов и сделок
    Включает сохранение, загрузку, экспорт и анализ исторических данных
    """
    
    def __init__(self, db: Database):
        self.db = db
        self.cache = {}
        self.cache_timeout = 60  # секунд
        
    async def save_signal_history(self, signal_data: Dict[str, Any]) -> int:
        """
        Сохранение сигнала в историю
        
        Args:
            signal_data: Данные сигнала
            
        Returns:
            ID сохраненного сигнала
        """
        try:
            signal_id = await self.db.save_signal(signal_data)
            
            # Добавляем в кэш
            symbol = signal_data.get('symbol')
            if symbol not in self.cache:
                self.cache[symbol] = []
            self.cache[symbol].append({
                'id': signal_id,
                'timestamp': datetime.now(),
                'data': signal_data
            })
            
            # Ограничиваем кэш
            if len(self.cache[symbol]) > 100:
                self.cache[symbol] = self.cache[symbol][-100:]
                
            logger.info(f"📝 Сигнал {signal_id} для {symbol} сохранен в историю")
            return signal_id
            
        except Exception as e:
            logger.error(f"Ошибка сохранения сигнала в историю: {e}")
            return 0
            
    async def get_signal_history(self, 
                                 symbol: Optional[str] = None,
                                 days: int = 30,
                                 limit: int = 100) -> List[Dict[str, Any]]:
        """
        Получение истории сигналов
        
        Args:
            symbol: Символ монеты (опционально)
            days: За сколько дней
            limit: Максимальное количество
            
        Returns:
            Список сигналов
        """
        try:
            start_date = (datetime.now() - timedelta(days=days)).isoformat()
            
            query = """
                SELECT id, symbol, timestamp, funding_rate, capital,
                       gross_profit, fees, net_profit, spread,
                       volume, open_interest, score, recommendation,
                       entered, executed, actual_profit, success
                FROM signals
                WHERE timestamp >= ?
            """
            params = [start_date]
            
            if symbol:
                query += " AND symbol = ?"
                params.append(symbol)
                
            query += " ORDER BY timestamp DESC LIMIT ?"
            params.append(limit)
            
            cursor = await self.db.conn.execute(query, params)
            rows = await cursor.fetchall()
            
            return [
                {
                    'id': row[0],
                    'symbol': row[1],
                    'timestamp': row[2],
                    'funding_rate': row[3],
                    'capital': row[4],
                    'gross_profit': row[5],
                    'fees': row[6],
                    'net_profit': row[7],
                    'spread': row[8],
                    'volume': row[9],
                    'open_interest': row[10],
                    'score': row[11],
                    'recommendation': row[12],
                    'entered': bool(row[13]),
                    'executed': bool(row[14]),
                    'actual_profit': row[15],
                    'success': bool(row[16]) if row[16] is not None else None
                }
                for row in rows
            ]
            
        except Exception as e:
            logger.error(f"Ошибка получения истории сигналов: {e}")
            return []
            
    async def get_symbol_history(self, symbol: str, days: int = 30) -> Dict[str, Any]:
        """
        Получение истории по конкретному символу
        
        Args:
            symbol: Символ монеты
            days: За сколько дней
            
        Returns:
            Статистика по символу
        """
        try:
            signals = await self.get_signal_history(symbol, days, limit=1000)
            
            if not signals:
                return {
                    'symbol': symbol,
                    'total_signals': 0,
                    'profitable': 0,
                    'win_rate': 0,
                    'total_profit': 0,
                    'avg_profit': 0,
                    'max_profit': 0,
                    'min_profit': 0
                }
                
            profitable = [s for s in signals if s.get('success') == True]
            profits = [s.get('net_profit', 0) for s in signals if s.get('executed')]
            
            return {
                'symbol': symbol,
                'total_signals': len(signals),
                'profitable': len(profitable),
                'win_rate': (len(profitable) / len(signals)) * 100 if signals else 0,
                'total_profit': sum(profits),
                'avg_profit': sum(profits) / len(profits) if profits else 0,
                'max_profit': max(profits) if profits else 0,
                'min_profit': min(profits) if profits else 0,
                'last_signal': signals[0] if signals else None,
                'best_signal': max(signals, key=lambda x: x.get('net_profit', 0)) if signals else None,
                'worst_signal': min(signals, key=lambda x: x.get('net_profit', 0)) if signals else None
            }
            
        except Exception as e:
            logger.error(f"Ошибка получения истории для {symbol}: {e}")
            return {}
            
    async def get_daily_history(self, days: int = 30) -> List[Dict[str, Any]]:
        """
        Получение дневной статистики
        
        Args:
            days: Количество дней
            
        Returns:
            Список дневной статистики
        """
        try:
            start_date = (datetime.now() - timedelta(days=days)).date()
            
            cursor = await self.db.conn.execute("""
                SELECT DATE(timestamp) as date,
                       COUNT(*) as total_signals,
                       SUM(CASE WHEN success = 1 THEN 1 ELSE 0 END) as profitable,
                       SUM(net_profit) as total_profit,
                       AVG(net_profit) as avg_profit,
                       MAX(net_profit) as max_profit,
                       MIN(net_profit) as min_profit
                FROM signals
                WHERE DATE(timestamp) >= ? AND executed = 1
                GROUP BY DATE(timestamp)
                ORDER BY DATE(timestamp) DESC
            """, (start_date.isoformat(),))
            
            rows = await cursor.fetchall()
            
            return [
                {
                    'date': row[0],
                    'total_signals': row[1],
                    'profitable': row[2],
                    'total_profit': row[3] or 0,
                    'avg_profit': row[4] or 0,
                    'max_profit': row[5] or 0,
                    'min_profit': row[6] or 0,
                    'win_rate': (row[2] / row[1] * 100) if row[1] > 0 else 0
                }
                for row in rows
            ]
            
        except Exception as e:
            logger.error(f"Ошибка получения дневной статистики: {e}")
            return []
            
    async def get_hourly_distribution(self, days: int = 30) -> Dict[str, Any]:
        """
        Получение распределения сигналов по часам
        
        Args:
            days: Количество дней
            
        Returns:
            Распределение по часам
        """
        try:
            start_date = (datetime.now() - timedelta(days=days)).isoformat()
            
            cursor = await self.db.conn.execute("""
                SELECT strftime('%H', timestamp) as hour,
                       COUNT(*) as total,
                       AVG(net_profit) as avg_profit,
                       SUM(CASE WHEN success = 1 THEN 1 ELSE 0 END) as profitable
                FROM signals
                WHERE timestamp >= ? AND executed = 1
                GROUP BY hour
                ORDER BY hour
            """, (start_date,))
            
            rows = await cursor.fetchall()
            
            hours = {}
            for row in rows:
                hour = int(row[0])
                hours[hour] = {
                    'total': row[1],
                    'avg_profit': row[2] or 0,
                    'profitable': row[3],
                    'win_rate': (row[3] / row[1] * 100) if row[1] > 0 else 0
                }
                
            return hours
            
        except Exception as e:
            logger.error(f"Ошибка получения часового распределения: {e}")
            return {}
            
    async def export_to_csv(self, 
                            filename: str,
                            symbol: Optional[str] = None,
                            days: int = 30) -> bool:
        """
        Экспорт истории в CSV файл
        
        Args:
            filename: Имя файла
            symbol: Символ монеты (опционально)
            days: За сколько дней
            
        Returns:
            True если успешно
        """
        try:
            signals = await self.get_signal_history(symbol, days, limit=10000)
            
            if not signals:
                logger.warning("Нет данных для экспорта")
                return False
                
            # Конвертируем в DataFrame
            df = pd.DataFrame(signals)
            
            # Сохраняем в CSV
            df.to_csv(filename, index=False, encoding='utf-8')
            
            logger.info(f"✅ Данные экспортированы в {filename} ({len(signals)} записей)")
            return True
            
        except Exception as e:
            logger.error(f"Ошибка экспорта в CSV: {e}")
            return False
            
    async def export_to_json(self, 
                             filename: str,
                             symbol: Optional[str] = None,
                             days: int = 30) -> bool:
        """
        Экспорт истории в JSON файл
        
        Args:
            filename: Имя файла
            symbol: Символ монеты (опционально)
            days: За сколько дней
            
        Returns:
            True если успешно
        """
        try:
            signals = await self.get_signal_history(symbol, days, limit=10000)
            
            if not signals:
                logger.warning("Нет данных для экспорта")
                return False
                
            # Сохраняем в JSON
            with open(filename, 'w', encoding='utf-8') as f:
                json.dump(signals, f, indent=2, default=str)
                
            logger.info(f"✅ Данные экспортированы в {filename} ({len(signals)} записей)")
            return True
            
        except Exception as e:
            logger.error(f"Ошибка экспорта в JSON: {e}")
            return False
            
    async def get_performance_metrics(self, days: int = 30) -> Dict[str, Any]:
        """
        Получение метрик производительности
        
        Args:
            days: Количество дней
            
        Returns:
            Метрики производительности
        """
        try:
            signals = await self.get_signal_history(None, days, limit=10000)
            
            if not signals:
                return {
                    'total_signals': 0,
                    'profitable': 0,
                    'win_rate': 0,
                    'total_profit': 0,
                    'avg_profit': 0,
                    'max_profit': 0,
                    'min_profit': 0,
                    'sharpe_ratio': 0,
                    'max_drawdown': 0
                }
                
            executed = [s for s in signals if s.get('executed')]
            profitable = [s for s in executed if s.get('success')]
            profits = [s.get('net_profit', 0) for s in executed]
            
            # Расчет коэффициента Шарпа
            import numpy as np
            if profits:
                returns_array = np.array(profits)
                mean_return = np.mean(returns_array)
                std_return = np.std(returns_array)
                sharpe_ratio = mean_return / std_return if std_return > 0 else 0
                
                # Максимальная просадка
                cumulative = np.cumsum(returns_array)
                running_max = np.maximum.accumulate(cumulative)
                drawdown = (cumulative - running_max) / running_max
                max_drawdown = np.min(drawdown) if len(drawdown) > 0 else 0
            else:
                sharpe_ratio = 0
                max_drawdown = 0
                
            return {
                'total_signals': len(signals),
                'executed_signals': len(executed),
                'profitable': len(profitable),
                'win_rate': (len(profitable) / len(executed) * 100) if executed else 0,
                'total_profit': sum(profits),
                'avg_profit': sum(profits) / len(profits) if profits else 0,
                'max_profit': max(profits) if profits else 0,
                'min_profit': min(profits) if profits else 0,
                'sharpe_ratio': sharpe_ratio,
                'max_drawdown': max_drawdown * 100  # в процентах
            }
            
        except Exception as e:
            logger.error(f"Ошибка получения метрик производительности: {e}")
            return {}
            
    async def get_top_symbols(self, days: int = 30, limit: int = 10) -> List[Dict[str, Any]]:
        """
        Получение топ символов по прибыльности
        
        Args:
            days: Количество дней
            limit: Количество символов
            
        Returns:
            Список топ символов
        """
        try:
            start_date = (datetime.now() - timedelta(days=days)).isoformat()
            
            cursor = await self.db.conn.execute("""
                SELECT symbol,
                       COUNT(*) as total_signals,
                       SUM(CASE WHEN success = 1 THEN 1 ELSE 0 END) as profitable,
                       SUM(net_profit) as total_profit,
                       AVG(net_profit) as avg_profit
                FROM signals
                WHERE timestamp >= ? AND executed = 1
                GROUP BY symbol
                ORDER BY total_profit DESC
                LIMIT ?
            """, (start_date, limit))
            
            rows = await cursor.fetchall()
            
            return [
                {
                    'symbol': row[0],
                    'total_signals': row[1],
                    'profitable': row[2],
                    'total_profit': row[3] or 0,
                    'avg_profit': row[4] or 0,
                    'win_rate': (row[2] / row[1] * 100) if row[1] > 0 else 0
                }
                for row in rows
            ]
            
        except Exception as e:
            logger.error(f"Ошибка получения топ символов: {e}")
            return []
            
    async def clear_old_history(self, days: int = 365) -> bool:
        """
        Очистка старой истории
        
        Args:
            days: Хранить данные за последние N дней
            
        Returns:
            True если успешно
        """
        try:
            cutoff_date = (datetime.now() - timedelta(days=days)).isoformat()
            
            # Удаляем старые сигналы
            await self.db.conn.execute("""
                DELETE FROM signals
                WHERE timestamp < ? AND executed = 0
            """, (cutoff_date,))
            
            await self.db.conn.commit()
            
            logger.info(f"🗑️ Очищена история старше {days} дней")
            return True
            
        except Exception as e:
            logger.error(f"Ошибка очистки истории: {e}")
            return False