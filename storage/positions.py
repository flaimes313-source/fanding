# storage/positions.py
from typing import Dict, Any, List, Optional
from datetime import datetime, timedelta
from database import Database
from logger import setup_logger

logger = setup_logger(__name__)

class PositionManager:
    """
    Класс для управления позициями
    Сохраняет и отслеживает открытые и закрытые позиции
    """
    
    def __init__(self, db: Database):
        self.db = db
        self.open_positions = {}
        
    async def open_position(self, position_data: Dict[str, Any]) -> int:
        """
        Открытие новой позиции
        
        Args:
            position_data: Данные позиции
            
        Returns:
            ID позиции
        """
        try:
            cursor = await self.db.conn.execute("""
                INSERT INTO positions (
                    symbol, signal_id, entry_time, entry_price,
                    entry_funding_rate, capital, leverage, side
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                position_data['symbol'],
                position_data.get('signal_id'),
                datetime.now().isoformat(),
                position_data['entry_price'],
                position_data.get('entry_funding_rate', 0),
                position_data['capital'],
                position_data.get('leverage', 1),
                position_data.get('side', 'long')
            ))
            
            await self.db.conn.commit()
            position_id = cursor.lastrowid
            
            # Сохраняем в кэш
            self.open_positions[position_id] = position_data
            
            logger.info(f"📈 Открыта позиция {position_id} для {position_data['symbol']}")
            return position_id
            
        except Exception as e:
            logger.error(f"Ошибка открытия позиции: {e}")
            return 0
            
    async def close_position(self, position_id: int, exit_data: Dict[str, Any]) -> bool:
        """
        Закрытие позиции
        
        Args:
            position_id: ID позиции
            exit_data: Данные выхода
            
        Returns:
            True если успешно
        """
        try:
            await self.db.conn.execute("""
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
                datetime.now().isoformat(),
                exit_data['exit_price'],
                exit_data.get('exit_funding_rate', 0),
                exit_data['gross_profit'],
                exit_data.get('fees', 0),
                exit_data['net_profit'],
                exit_data.get('profit_percentage', 0),
                exit_data.get('hold_time_minutes', 0),
                position_id
            ))
            
            await self.db.conn.commit()
            
            # Удаляем из кэша
            if position_id in self.open_positions:
                del self.open_positions[position_id]
                
            logger.info(f"📉 Закрыта позиция {position_id} с прибылью ${exit_data['net_profit']:.2f}")
            return True
            
        except Exception as e:
            logger.error(f"Ошибка закрытия позиции: {e}")
            return False
            
    async def get_open_positions(self) -> List[Dict[str, Any]]:
        """
        Получение всех открытых позиций
        
        Returns:
            Список открытых позиций
        """
        try:
            cursor = await self.db.conn.execute("""
                SELECT id, symbol, entry_time, entry_price,
                       entry_funding_rate, capital, leverage, side
                FROM positions
                WHERE exit_time IS NULL
            """)
            
            rows = await cursor.fetchall()
            
            return [
                {
                    'id': row[0],
                    'symbol': row[1],
                    'entry_time': row[2],
                    'entry_price': row[3],
                    'entry_funding_rate': row[4],
                    'capital': row[5],
                    'leverage': row[6],
                    'side': row[7]
                }
                for row in rows
            ]
            
        except Exception as e:
            logger.error(f"Ошибка получения открытых позиций: {e}")
            return []
            
    async def get_position_history(self, 
                                   symbol: Optional[str] = None,
                                   days: int = 30) -> List[Dict[str, Any]]:
        """
        Получение истории позиций
        
        Args:
            symbol: Символ монеты (опционально)
            days: За сколько дней
            
        Returns:
            Список позиций
        """
        try:
            start_date = (datetime.now() - timedelta(days=days)).isoformat()
            
            query = """
                SELECT id, symbol, entry_time, entry_price,
                       exit_time, exit_price, gross_profit,
                       fees, net_profit, profit_percentage,
                       hold_time_minutes, side
                FROM positions
                WHERE entry_time >= ?
            """
            params = [start_date]
            
            if symbol:
                query += " AND symbol = ?"
                params.append(symbol)
                
            query += " ORDER BY entry_time DESC"
            
            cursor = await self.db.conn.execute(query, params)
            rows = await cursor.fetchall()
            
            return [
                {
                    'id': row[0],
                    'symbol': row[1],
                    'entry_time': row[2],
                    'entry_price': row[3],
                    'exit_time': row[4],
                    'exit_price': row[5],
                    'gross_profit': row[6] or 0,
                    'fees': row[7] or 0,
                    'net_profit': row[8] or 0,
                    'profit_percentage': row[9] or 0,
                    'hold_time_minutes': row[10] or 0,
                    'side': row[11]
                }
                for row in rows
            ]
            
        except Exception as e:
            logger.error(f"Ошибка получения истории позиций: {e}")
            return []