# database.py
import aiosqlite
from datetime import datetime, timedelta
from typing import List, Dict, Any, Optional
import json
from pathlib import Path
from logger import setup_logger

logger = setup_logger(__name__)

class Database:
    """Класс для работы с базой данных SQLite"""
    
    def __init__(self, db_path: str = "data/funding_bot.db"):
        self.db_path = db_path
        self.conn = None
        
        # Создаем папку для данных если её нет
        Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        
    async def initialize(self):
        """Инициализация базы данных"""
        self.conn = await aiosqlite.connect(self.db_path)
        await self._create_tables()
        logger.info(f"✅ База данных инициализирована: {self.db_path}")
        
    async def _create_tables(self):
        """Создание всех необходимых таблиц"""
        await self.conn.executescript("""
            -- Таблица сигналов
            CREATE TABLE IF NOT EXISTS signals (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                symbol TEXT NOT NULL,
                timestamp DATETIME NOT NULL,
                funding_rate REAL,
                predicted_funding REAL,
                capital REAL,
                gross_profit REAL,
                fees REAL,
                net_profit REAL,
                spread REAL,
                volume REAL,
                open_interest REAL,
                score INTEGER,
                recommendation TEXT,
                entered BOOLEAN DEFAULT 0,
                executed BOOLEAN DEFAULT 0,
                actual_profit REAL,
                success BOOLEAN,
                exit_reason TEXT,
                funding_trend TEXT,
                oi_score INTEGER,
                time_until_minutes REAL,
                spread_percent REAL
            );
            
            -- Таблица позиций
            CREATE TABLE IF NOT EXISTS positions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                symbol TEXT NOT NULL,
                signal_id INTEGER,
                entry_time DATETIME NOT NULL,
                entry_price REAL,
                entry_funding_rate REAL,
                capital REAL,
                leverage INTEGER,
                side TEXT,
                exit_time DATETIME,
                exit_price REAL,
                exit_funding_rate REAL,
                gross_profit REAL,
                fees REAL,
                net_profit REAL,
                profit_percentage REAL,
                hold_time_minutes INTEGER,
                FOREIGN KEY (signal_id) REFERENCES signals (id)
            );
            
            -- Таблица рыночных данных
            CREATE TABLE IF NOT EXISTS market_data (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                symbol TEXT NOT NULL,
                timestamp DATETIME NOT NULL,
                spot_price REAL,
                futures_price REAL,
                funding_rate REAL,
                predicted_funding REAL,
                funding_time DATETIME,
                time_until_funding INTEGER,
                volume REAL,
                open_interest REAL,
                spread REAL,
                oi_change_percent REAL,
                volume_change_percent REAL
            );
            
            -- Таблица статистики
            CREATE TABLE IF NOT EXISTS statistics (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                date DATE NOT NULL,
                total_signals INTEGER,
                profitable_signals INTEGER,
                total_profit REAL,
                avg_profit REAL,
                max_profit REAL,
                min_profit REAL,
                win_rate REAL,
                UNIQUE(date)
            );
            
            -- Таблица для отслеживания уведомлений
            CREATE TABLE IF NOT EXISTS notifications (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                signal_id INTEGER,
                symbol TEXT NOT NULL,
                notification_time DATETIME NOT NULL,
                notification_type TEXT,
                funding_rate REAL,
                time_until_minutes REAL,
                FOREIGN KEY (signal_id) REFERENCES signals (id)
            );
            
            -- Индексы для быстрого поиска
            CREATE INDEX IF NOT EXISTS idx_signals_timestamp ON signals(timestamp);
            CREATE INDEX IF NOT EXISTS idx_signals_symbol ON signals(symbol);
            CREATE INDEX IF NOT EXISTS idx_signals_score ON signals(score);
            CREATE INDEX IF NOT EXISTS idx_positions_entry_time ON positions(entry_time);
            CREATE INDEX IF NOT EXISTS idx_market_data_timestamp ON market_data(timestamp);
            CREATE INDEX IF NOT EXISTS idx_market_data_symbol ON market_data(symbol);
            CREATE INDEX IF NOT EXISTS idx_notifications_symbol ON notifications(symbol);
            CREATE INDEX IF NOT EXISTS idx_notifications_time ON notifications(notification_time);
        """)
        await self.conn.commit()
        
    async def save_signal(self, signal_data: Dict[str, Any]) -> int:
        """
        Сохранение сигнала в БД с новыми полями
        
        Args:
            signal_data: Данные сигнала
            
        Returns:
            ID сохраненного сигнала
        """
        try:
            cursor = await self.conn.execute("""
                INSERT INTO signals (
                    symbol, timestamp, funding_rate, predicted_funding,
                    capital, gross_profit, fees, net_profit,
                    spread, volume, open_interest, score, recommendation,
                    funding_trend, oi_score, time_until_minutes, spread_percent
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                signal_data.get('symbol'),
                datetime.now().isoformat(),
                signal_data.get('funding_rate', 0),
                signal_data.get('predicted_funding', 0),
                signal_data.get('capital', 0),
                signal_data.get('gross_profit', 0),
                signal_data.get('total_fees', 0),
                signal_data.get('net_profit', 0),
                signal_data.get('spread', 0),
                signal_data.get('volume', 0),
                signal_data.get('open_interest', 0),
                signal_data.get('score', 0),
                signal_data.get('recommendation', ''),
                signal_data.get('funding_trend', {}).get('trend', 'unknown'),
                signal_data.get('oi_score', 0),
                signal_data.get('time_until_minutes', 0),
                signal_data.get('spread_percent', 0)
            ))
            await self.conn.commit()
            signal_id = cursor.lastrowid
            logger.debug(f"💾 Сигнал {signal_id} для {signal_data.get('symbol')} сохранен")
            return signal_id
            
        except Exception as e:
            logger.error(f"❌ Ошибка сохранения сигнала: {e}")
            return 0
            
    async def save_notification(self, signal_id: int, symbol: str, 
                                notification_type: str, funding_rate: float,
                                time_until_minutes: float):
        """
        Сохранение информации об отправленном уведомлении
        
        Args:
            signal_id: ID сигнала
            symbol: Символ монеты
            notification_type: Тип уведомления
            funding_rate: Текущий funding rate
            time_until_minutes: Минут до funding
        """
        try:
            await self.conn.execute("""
                INSERT INTO notifications (
                    signal_id, symbol, notification_time, 
                    notification_type, funding_rate, time_until_minutes
                ) VALUES (?, ?, ?, ?, ?, ?)
            """, (
                signal_id,
                symbol,
                datetime.now().isoformat(),
                notification_type,
                funding_rate,
                time_until_minutes
            ))
            await self.conn.commit()
            
        except Exception as e:
            logger.error(f"❌ Ошибка сохранения уведомления: {e}")
            
    async def save_market_data(self, data: Dict[str, Any]):
        """
        Сохранение рыночных данных
        
        Args:
            data: Данные рынка
        """
        try:
            await self.conn.execute("""
                INSERT INTO market_data (
                    symbol, timestamp, spot_price, futures_price,
                    funding_rate, predicted_funding, funding_time,
                    time_until_funding, volume, open_interest, spread,
                    oi_change_percent, volume_change_percent
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                data.get('symbol'),
                datetime.now().isoformat(),
                data.get('spot_price'),
                data.get('futures_price'),
                data.get('funding_rate'),
                data.get('predicted_funding'),
                data.get('funding_time'),
                data.get('time_until'),
                data.get('volume'),
                data.get('open_interest'),
                data.get('spread'),
                data.get('oi_change_percent', 0),
                data.get('volume_change_percent', 0)
            ))
            await self.conn.commit()
            
        except Exception as e:
            logger.error(f"❌ Ошибка сохранения рыночных данных: {e}")
            
    async def update_position(self, position_data: Dict[str, Any]):
        """
        Обновление информации о позиции
        
        Args:
            position_data: Данные позиции
        """
        try:
            await self.conn.execute("""
                UPDATE positions SET
                    exit_time = ?,
                    exit_price = ?,
                    exit_funding_rate = ?,
                    gross_profit = ?,
                    fees = ?,
                    net_profit = ?,
                    profit_percentage = ?,
                    hold_time_minutes = ?
                WHERE id = ?
            """, (
                position_data.get('exit_time'),
                position_data.get('exit_price'),
                position_data.get('exit_funding_rate'),
                position_data.get('gross_profit'),
                position_data.get('fees'),
                position_data.get('net_profit'),
                position_data.get('profit_percentage'),
                position_data.get('hold_time_minutes'),
                position_data['id']
            ))
            await self.conn.commit()
            
        except Exception as e:
            logger.error(f"❌ Ошибка обновления позиции: {e}")
            
    async def get_statistics(self, days: int = 30) -> Dict[str, Any]:
        """
        Получение статистики за период
        
        Args:
            days: Количество дней
            
        Returns:
            Словарь со статистикой
        """
        try:
            start_date = (datetime.now() - timedelta(days=days)).isoformat()
            
            cursor = await self.conn.execute("""
                SELECT 
                    COUNT(*) as total_signals,
                    SUM(CASE WHEN success = 1 THEN 1 ELSE 0 END) as profitable,
                    COALESCE(SUM(net_profit), 0) as total_profit,
                    COALESCE(AVG(net_profit), 0) as avg_profit,
                    COALESCE(MAX(net_profit), 0) as max_profit,
                    COALESCE(MIN(net_profit), 0) as min_profit,
                    COALESCE(AVG(CASE WHEN success = 1 THEN net_profit ELSE NULL END), 0) as avg_profit_success,
                    COALESCE(COUNT(DISTINCT symbol), 0) as unique_symbols
                FROM signals
                WHERE timestamp >= ? AND executed = 1
            """, (start_date,))
            
            result = await cursor.fetchone()
            
            total = result[0] or 0
            profitable = result[1] or 0
            
            return {
                'total_signals': total,
                'profitable': profitable,
                'total_profit': result[2] or 0,
                'avg_profit': result[3] or 0,
                'max_profit': result[4] or 0,
                'min_profit': result[5] or 0,
                'avg_profit_success': result[6] or 0,
                'unique_symbols': result[7] or 0,
                'win_rate': (profitable / total * 100) if total > 0 else 0
            }
            
        except Exception as e:
            logger.error(f"❌ Ошибка получения статистики: {e}")
            return {}
            
    async def get_top_performers(self, limit: int = 10) -> List[Dict[str, Any]]:
        """
        Получение лучших сигналов
        
        Args:
            limit: Количество
            
        Returns:
            Список лучших сигналов
        """
        try:
            cursor = await self.conn.execute("""
                SELECT symbol, net_profit, timestamp, score, funding_rate, volume
                FROM signals
                WHERE executed = 1 AND success = 1
                ORDER BY net_profit DESC
                LIMIT ?
            """, (limit,))
            
            rows = await cursor.fetchall()
            return [
                {
                    'symbol': row[0],
                    'net_profit': row[1],
                    'timestamp': row[2],
                    'score': row[3],
                    'funding_rate': row[4],
                    'volume': row[5]
                }
                for row in rows
            ]
            
        except Exception as e:
            logger.error(f"❌ Ошибка получения топа: {e}")
            return []
            
    async def get_daily_statistics(self, date: str) -> Dict[str, Any]:
        """
        Получение статистики за конкретный день
        
        Args:
            date: Дата в формате YYYY-MM-DD
            
        Returns:
            Статистика за день
        """
        try:
            cursor = await self.conn.execute("""
                SELECT 
                    COUNT(*) as total,
                    SUM(CASE WHEN success = 1 THEN 1 ELSE 0 END) as profitable,
                    SUM(net_profit) as total_profit,
                    AVG(net_profit) as avg_profit
                FROM signals
                WHERE DATE(timestamp) = ? AND executed = 1
            """, (date,))
            
            result = await cursor.fetchone()
            return {
                'total': result[0] or 0,
                'profitable': result[1] or 0,
                'total_profit': result[2] or 0,
                'avg_profit': result[3] or 0
            }
            
        except Exception as e:
            logger.error(f"❌ Ошибка получения статистики за день: {e}")
            return {}
            
    async def get_notifications_count(self, symbol: str, hours: int = 24) -> int:
        """
        Получение количества уведомлений по символу за период
        
        Args:
            symbol: Символ монеты
            hours: Количество часов
            
        Returns:
            Количество уведомлений
        """
        try:
            start_time = (datetime.now() - timedelta(hours=hours)).isoformat()
            
            cursor = await self.conn.execute("""
                SELECT COUNT(*)
                FROM notifications
                WHERE symbol = ? AND notification_time >= ?
            """, (symbol, start_time))
            
            result = await cursor.fetchone()
            return result[0] if result else 0
            
        except Exception as e:
            logger.error(f"❌ Ошибка получения количества уведомлений: {e}")
            return 0
            
    async def get_symbol_statistics(self, symbol: str, days: int = 30) -> Dict[str, Any]:
        """
        Получение статистики по конкретному символу
        
        Args:
            symbol: Символ монеты
            days: Количество дней
            
        Returns:
            Статистика по символу
        """
        try:
            start_date = (datetime.now() - timedelta(days=days)).isoformat()
            
            cursor = await self.conn.execute("""
                SELECT 
                    COUNT(*) as total,
                    SUM(CASE WHEN success = 1 THEN 1 ELSE 0 END) as profitable,
                    SUM(net_profit) as total_profit,
                    AVG(net_profit) as avg_profit,
                    MAX(net_profit) as max_profit,
                    MIN(net_profit) as min_profit,
                    AVG(score) as avg_score
                FROM signals
                WHERE symbol = ? AND timestamp >= ? AND executed = 1
            """, (symbol, start_date))
            
            result = await cursor.fetchone()
            
            total = result[0] or 0
            profitable = result[1] or 0
            
            return {
                'symbol': symbol,
                'total_signals': total,
                'profitable': profitable,
                'total_profit': result[2] or 0,
                'avg_profit': result[3] or 0,
                'max_profit': result[4] or 0,
                'min_profit': result[5] or 0,
                'avg_score': result[6] or 0,
                'win_rate': (profitable / total * 100) if total > 0 else 0
            }
            
        except Exception as e:
            logger.error(f"❌ Ошибка получения статистики по символу: {e}")
            return {}
            
    async def get_recent_signals(self, limit: int = 20) -> List[Dict[str, Any]]:
        """
        Получение последних сигналов
        
        Args:
            limit: Количество
            
        Returns:
            Список последних сигналов
        """
        try:
            cursor = await self.conn.execute("""
                SELECT id, symbol, timestamp, funding_rate, net_profit, 
                       score, recommendation, success
                FROM signals
                ORDER BY timestamp DESC
                LIMIT ?
            """, (limit,))
            
            rows = await cursor.fetchall()
            return [
                {
                    'id': row[0],
                    'symbol': row[1],
                    'timestamp': row[2],
                    'funding_rate': row[3],
                    'net_profit': row[4] or 0,
                    'score': row[5] or 0,
                    'recommendation': row[6],
                    'success': row[7] if row[7] is not None else None
                }
                for row in rows
            ]
            
        except Exception as e:
            logger.error(f"❌ Ошибка получения последних сигналов: {e}")
            return []
            
    async def get_active_signals(self) -> List[Dict[str, Any]]:
        """
        Получение активных сигналов (не выполненных)
        
        Returns:
            Список активных сигналов
        """
        try:
            cursor = await self.conn.execute("""
                SELECT id, symbol, timestamp, funding_rate, net_profit, 
                       score, time_until_minutes
                FROM signals
                WHERE executed = 0 AND entered = 0
                ORDER BY timestamp DESC
                LIMIT 50
            """)
            
            rows = await cursor.fetchall()
            return [
                {
                    'id': row[0],
                    'symbol': row[1],
                    'timestamp': row[2],
                    'funding_rate': row[3],
                    'net_profit': row[4] or 0,
                    'score': row[5] or 0,
                    'time_until_minutes': row[6] or 0
                }
                for row in rows
            ]
            
        except Exception as e:
            logger.error(f"❌ Ошибка получения активных сигналов: {e}")
            return []
            
    async def mark_signal_executed(self, signal_id: int, success: bool, 
                                   actual_profit: float, exit_reason: str = None):
        """
        Отметка сигнала как выполненного
        
        Args:
            signal_id: ID сигнала
            success: Успешность
            actual_profit: Фактическая прибыль
            exit_reason: Причина выхода
        """
        try:
            await self.conn.execute("""
                UPDATE signals SET
                    executed = 1,
                    success = ?,
                    actual_profit = ?,
                    exit_reason = ?
                WHERE id = ?
            """, (success, actual_profit, exit_reason, signal_id))
            await self.conn.commit()
            
        except Exception as e:
            logger.error(f"❌ Ошибка отметки сигнала как выполненного: {e}")
            
    async def cleanup_old_data(self, days: int = 90):
        """
        Очистка старых данных
        
        Args:
            days: Хранить данные за последние N дней
        """
        try:
            cutoff_date = (datetime.now() - timedelta(days=days)).isoformat()
            
            # Удаляем старые сигналы (не выполненные)
            await self.conn.execute("""
                DELETE FROM signals
                WHERE timestamp < ? AND executed = 0
            """, (cutoff_date,))
            
            # Удаляем старые уведомления
            await self.conn.execute("""
                DELETE FROM notifications
                WHERE notification_time < ?
            """, (cutoff_date,))
            
            await self.conn.commit()
            logger.info(f"🗑️ Очищены данные старше {days} дней")
            
        except Exception as e:
            logger.error(f"❌ Ошибка очистки данных: {e}")
            
    async def get_db_stats(self) -> Dict[str, Any]:
        """
        Получение статистики базы данных
        
        Returns:
            Статистика БД
        """
        try:
            cursor = await self.conn.execute("""
                SELECT 
                    (SELECT COUNT(*) FROM signals) as total_signals,
                    (SELECT COUNT(*) FROM signals WHERE executed = 1) as executed_signals,
                    (SELECT COUNT(*) FROM signals WHERE success = 1) as successful_signals,
                    (SELECT COUNT(*) FROM notifications) as total_notifications,
                    (SELECT COUNT(DISTINCT symbol) FROM signals) as unique_symbols
            """)
            
            result = await cursor.fetchone()
            return {
                'total_signals': result[0] or 0,
                'executed_signals': result[1] or 0,
                'successful_signals': result[2] or 0,
                'total_notifications': result[3] or 0,
                'unique_symbols': result[4] or 0
            }
            
        except Exception as e:
            logger.error(f"❌ Ошибка получения статистики БД: {e}")
            return {}
            
    async def close(self):
        """Закрытие соединения с БД"""
        if self.conn:
            try:
                await self.conn.close()
                logger.info("✅ Соединение с базой данных закрыто")
            except Exception as e:
                logger.error(f"❌ Ошибка закрытия БД: {e}")