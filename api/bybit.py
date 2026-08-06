# api/bybit.py
import aiohttp
import asyncio
from typing import Dict, List, Any, Optional
from datetime import datetime, timedelta
import json
from config import Config
from logger import setup_logger

logger = setup_logger(__name__)

class BybitAPI:
    """Класс для работы с публичным API Bybit (без ключей)"""
    
    def __init__(self, config: Config):
        self.config = config
        self.base_url = "https://api.bybit.com"
        self.session = None
        self._cache = {}
        self._cache_timeout = 30
        
    async def initialize(self):
        """Инициализация HTTP сессии"""
        self.session = aiohttp.ClientSession()
        logger.info("✅ Публичный API Bybit инициализирован")
        return True
        
    def _get_cache_key(self, symbol: str, data_type: str) -> str:
        return f"{symbol}_{data_type}"
        
    def _is_cache_valid(self, key: str) -> bool:
        if key not in self._cache:
            return False
        timestamp, _ = self._cache[key]
        return (datetime.now() - timestamp).total_seconds() < self._cache_timeout
        
    async def _make_request(self, endpoint: str, params: Dict = None, max_retries: int = 3) -> Dict:
        """Выполнение HTTP запроса к публичному API"""
        for attempt in range(max_retries):
            try:
                url = f"{self.base_url}{endpoint}"
                headers = {
                    'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'
                }
                
                async with self.session.get(url, params=params, headers=headers) as response:
                    if response.status == 200:
                        return await response.json()
                    elif response.status == 403:
                        wait_time = (attempt + 1) * 2
                        logger.debug(f"⚠️ Ошибка 403, попытка {attempt + 1}/{max_retries}, ждем {wait_time}с...")
                        await asyncio.sleep(wait_time)
                        continue
                    else:
                        logger.error(f"Ошибка API: {response.status}")
                        return {}
            except Exception as e:
                logger.error(f"Ошибка запроса к API: {e}")
                if attempt < max_retries - 1:
                    await asyncio.sleep(1)
                    continue
                return {}
        return {}
    
    async def get_all_tickers_batch(self) -> Dict[str, Dict]:
        """
        Получаем данные по ВСЕМ фьючерсам ОДНИМ ЗАПРОСОМ
        """
        try:
            cache_key = "all_tickers_batch"
            if self._is_cache_valid(cache_key):
                _, data = self._cache[cache_key]
                logger.info(f"📊 Из кэша: данные по {len(data)} фьючерсам")
                return data
                
            logger.info("🔄 Получение данных по ВСЕМ фьючерсам одним запросом...")
            
            response = await self._make_request("/v5/market/tickers", {
                "category": "linear"
            })
            
            result = {}
            
            if response and response.get('retCode') == 0:
                data = response.get('result', {}).get('list', [])
                
                # Логируем первый элемент для отладки
                if data:
                    logger.info(f"🔍 Пример данных API (первый элемент):")
                    first_item = data[0]
                    for key, value in first_item.items():
                        logger.info(f"   {key}: {value} (тип: {type(value).__name__})")
                
                for item in data:
                    symbol = item.get('symbol')
                    if symbol and symbol.endswith('USDT'):
                        # ПРОБЛЕМА: правильное поле для funding rate
                        # Bybit API использует "fundingRate" (с большой R)
                        funding_rate = item.get('fundingRate', 0)
                        
                        # Если fundingRate не найден, пробуем другие варианты
                        if funding_rate == 0:
                            funding_rate = item.get('funding_rate', 0)
                        
                        # Проверяем, что funding_rate - это число
                        try:
                            funding_rate = float(funding_rate)
                        except (ValueError, TypeError):
                            funding_rate = 0
                        
                        result[symbol] = {
                            'symbol': symbol,
                            'last_price': float(item.get('lastPrice', 0)),
                            'mark_price': float(item.get('markPrice', 0)),
                            'index_price': float(item.get('indexPrice', 0)),
                            'volume_24h': float(item.get('volume24h', 0)),
                            'turnover_24h': float(item.get('turnover24h', 0)),
                            'funding_rate': funding_rate,  # ← ИСПРАВЛЕНО
                            'open_interest': float(item.get('openInterest', 0))
                        }
                
                # Логируем найденные funding rate для отладки
                funding_rates = {}
                for sym, data in list(result.items())[:10]:
                    funding_rates[sym] = data.get('funding_rate', 0)
                
                logger.info(f"📊 Примеры funding rate (первые 10):")
                for sym, rate in funding_rates.items():
                    logger.info(f"   {sym}: {rate:.6f} ({rate*100:.4f}%)")
                
                logger.info(f"✅ Получены данные по {len(result)} фьючерсам")
                self._cache[cache_key] = (datetime.now(), result)
                return result
            else:
                logger.error(f"❌ Ошибка API: {response}")
                return {}
                
        except Exception as e:
            logger.error(f"❌ Ошибка получения данных: {e}")
            import traceback
            traceback.print_exc()
            return {}
            
    async def get_all_futures_symbols(self) -> List[str]:
        """Получение всех USDT Perpetual фьючерсов"""
        try:
            cache_key = "all_symbols"
            if self._is_cache_valid(cache_key):
                _, symbols = self._cache[cache_key]
                return symbols
                
            symbols = []
            
            response = await self._make_request("/v5/market/instruments-info", {
                "category": "linear"
            })
            
            if response and response.get('retCode') == 0:
                data = response.get('result', {}).get('list', [])
                
                for item in data:
                    symbol = item.get('symbol')
                    if symbol and symbol.endswith('USDT'):
                        status = item.get('status', '')
                        if status.upper() == 'TRADING':
                            symbols.append(symbol)
                            
                logger.info(f"📊 Найдено {len(symbols)} USDT Perpetual фьючерсов")
            
            if not symbols:
                logger.warning("⚠️ Не удалось получить список фьючерсов. Использую запасной список.")
                symbols = self._get_fallback_symbols()
                
            self._cache[cache_key] = (datetime.now(), symbols)
            return symbols
            
        except Exception as e:
            logger.error(f"❌ Ошибка получения списка фьючерсов: {e}")
            return self._get_fallback_symbols()
            
    def _get_fallback_symbols(self) -> List[str]:
        """Запасной список популярных фьючерсов"""
        return [
            'BTCUSDT', 'ETHUSDT', 'SOLUSDT', 'XRPUSDT', 'DOGEUSDT',
            'ADAUSDT', 'DOTUSDT', 'LINKUSDT', 'MATICUSDT', 'AVAXUSDT',
            'UNIUSDT', 'ATOMUSDT', 'LTCUSDT', 'NEARUSDT', 'APTUSDT',
            'ARBUSDT', 'OPUSDT', 'INJUSDT', 'SEIUSDT', 'SUIUSDT',
            'PEPEUSDT', 'WIFUSDT', 'BONKUSDT', 'FLOKIUSDT', 'SHIBUSDT'
        ]
            
    async def get_ticker(self, symbol: str) -> Dict[str, Any]:
        """Получение данных тикера для символа"""
        try:
            batch_data = await self.get_all_tickers_batch()
            if symbol in batch_data:
                return batch_data[symbol]
                
            cache_key = self._get_cache_key(symbol, 'ticker')
            if self._is_cache_valid(cache_key):
                _, data = self._cache[cache_key]
                return data
                
            await asyncio.sleep(0.1)
            
            response = await self._make_request("/v5/market/tickers", {
                "category": "linear",
                "symbol": symbol
            })
            
            if response and response.get('retCode') == 0:
                data = response.get('result', {}).get('list', [])
                if data:
                    item = data[0]
                    funding_rate = item.get('fundingRate', 0)
                    if funding_rate == 0:
                        funding_rate = item.get('funding_rate', 0)
                    try:
                        funding_rate = float(funding_rate)
                    except (ValueError, TypeError):
                        funding_rate = 0
                        
                    result = {
                        'symbol': item.get('symbol'),
                        'last_price': float(item.get('lastPrice', 0)),
                        'mark_price': float(item.get('markPrice', 0)),
                        'index_price': float(item.get('indexPrice', 0)),
                        'volume_24h': float(item.get('volume24h', 0)),
                        'turnover_24h': float(item.get('turnover24h', 0)),
                        'funding_rate': funding_rate,
                        'open_interest': float(item.get('openInterest', 0))
                    }
                    self._cache[cache_key] = (datetime.now(), result)
                    return result
                    
            return {}
            
        except Exception as e:
            logger.debug(f"Ошибка получения тикера для {symbol}: {e}")
            return {}
            
    async def get_spot_price(self, symbol: str) -> Optional[float]:
        """Получение Spot цены"""
        try:
            spot_symbol = symbol.replace('USDT', 'USDT')
            await asyncio.sleep(0.1)
            
            response = await self._make_request("/v5/market/tickers", {
                "category": "spot",
                "symbol": spot_symbol
            })
            
            if response and response.get('retCode') == 0:
                data = response.get('result', {}).get('list', [])
                if data:
                    return float(data[0].get('lastPrice', 0))
                    
            return None
            
        except Exception as e:
            logger.debug(f"Ошибка получения Spot цены для {symbol}: {e}")
            return None
            
    async def get_futures_price(self, symbol: str) -> Optional[float]:
        """Получение цены фьючерса"""
        try:
            ticker = await self.get_ticker(symbol)
            return ticker.get('last_price')
        except Exception:
            return None
            
    async def get_funding_rate(self, symbol: str) -> Dict[str, Any]:
        """Получение информации о funding rate"""
        try:
            ticker = await self.get_ticker(symbol)
            funding_rate = ticker.get('funding_rate', 0)
            
            # Детальное логирование для отладки
            if funding_rate == 0:
                logger.debug(f"⚠️ Funding rate для {symbol} = 0, проверяем данные: {ticker}")
            
            now = datetime.utcnow()
            hour = now.hour
            
            if hour < 8:
                next_hour = 8
            elif hour < 16:
                next_hour = 16
            else:
                next_hour = 0
                
            next_funding = datetime(
                now.year, now.month, now.day, 
                next_hour, 0, 0
            )
            
            if next_hour == 0:
                next_funding += timedelta(days=1)
                
            time_until = (next_funding - now).total_seconds()
            
            return {
                'funding_rate': funding_rate,
                'predicted_funding': funding_rate * 1.1,
                'funding_time': next_funding,
                'time_until': time_until
            }
            
        except Exception as e:
            logger.debug(f"Ошибка получения funding для {symbol}: {e}")
            return {
                'funding_rate': 0,
                'predicted_funding': 0,
                'funding_time': datetime.now(),
                'time_until': 0
            }
            
    async def get_funding_history(self, symbol: str, limit: int = 30) -> List[Dict]:
        """Получение истории funding rate"""
        try:
            response = await self._make_request("/v5/market/funding/history", {
                "category": "linear",
                "symbol": symbol,
                "limit": limit
            })
            
            history = []
            if response and response.get('retCode') == 0:
                for item in response.get('result', {}).get('list', []):
                    history.append({
                        'timestamp': datetime.fromtimestamp(int(item['fundingTime']) / 1000),
                        'funding_rate': float(item['fundingRate'])
                    })
                    
            return history
            
        except Exception as e:
            logger.debug(f"Ошибка получения истории funding для {symbol}: {e}")
            return []
            
    async def get_open_interest(self, symbol: str) -> float:
        """Получение Open Interest"""
        try:
            ticker = await self.get_ticker(symbol)
            return ticker.get('open_interest', 0)
        except Exception:
            return 0
            
    async def get_volume(self, symbol: str) -> float:
        """Получение объема торгов за 24 часа"""
        try:
            ticker = await self.get_ticker(symbol)
            return ticker.get('turnover_24h', 0)
        except Exception:
            return 0
            
    async def get_order_book(self, symbol: str, limit: int = 20) -> Dict[str, List]:
        """Получение стакана заявок"""
        try:
            response = await self._make_request("/v5/market/orderbook", {
                "category": "linear",
                "symbol": symbol,
                "limit": limit
            })
            
            if response and response.get('retCode') == 0:
                data = response.get('result', {})
                return {
                    'bids': [[float(b[0]), float(b[1])] for b in data.get('b', [])],
                    'asks': [[float(a[0]), float(a[1])] for a in data.get('a', [])]
                }
                
            return {'bids': [], 'asks': []}
            
        except Exception as e:
            logger.debug(f"Ошибка получения стакана для {symbol}: {e}")
            return {'bids': [], 'asks': []}
            
    async def calculate_slippage(self, symbol: str, amount: float, side: str) -> float:
        """Расчет проскальзывания"""
        try:
            order_book = await self.get_order_book(symbol, 20)
            
            if side == 'buy':
                asks = order_book['asks']
                if not asks:
                    return 0
                    
                total_cost = 0
                total_volume = 0
                remaining = amount
                
                for price, volume in asks:
                    if total_volume >= amount:
                        break
                    if volume >= remaining:
                        total_cost += price * remaining
                        total_volume += remaining
                        break
                    else:
                        total_cost += price * volume
                        total_volume += volume
                        remaining -= volume
                        
                if total_volume < amount:
                    return 0.01
                    
                avg_price = total_cost / total_volume
                current_price = await self.get_futures_price(symbol)
                
                if current_price and current_price > 0:
                    return max(0, (avg_price - current_price) / current_price)
                    
            elif side == 'sell':
                bids = order_book['bids']
                if not bids:
                    return 0
                    
                total_revenue = 0
                total_volume = 0
                remaining = amount
                
                for price, volume in bids:
                    if total_volume >= amount:
                        break
                    if volume >= remaining:
                        total_revenue += price * remaining
                        total_volume += remaining
                        break
                    else:
                        total_revenue += price * volume
                        total_volume += volume
                        remaining -= volume
                        
                if total_volume < amount:
                    return 0.01
                    
                avg_price = total_revenue / total_volume
                current_price = await self.get_futures_price(symbol)
                
                if current_price and current_price > 0:
                    return max(0, (current_price - avg_price) / current_price)
                    
            return 0
            
        except Exception as e:
            logger.debug(f"Ошибка расчета проскальзывания: {e}")
            return 0
            
    async def close(self):
        """Закрытие HTTP сессии"""
        if self.session:
            await self.session.close()
            logger.info("✅ HTTP сессия закрыта")