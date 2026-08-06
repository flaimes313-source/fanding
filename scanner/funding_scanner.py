# scanner/funding_scanner.py
import asyncio
from typing import List, Dict, Any, Optional
from datetime import datetime, timedelta
from api.bybit import BybitAPI
from analysis.calculator import ProfitCalculator
from analysis.fees import FeeCalculator
from analysis.filters import SignalFilter
from analysis.score import SignalScorer
from analysis.profit import ProfitAnalyzer
from config import Config
from logger import setup_logger

logger = setup_logger(__name__)

class FundingScanner:
    """Сканер funding rate - ТОЛЬКО ПОЛОЖИТЕЛЬНЫЙ FUNDING"""
    
    def __init__(self, api: BybitAPI, config: Config):
        self.api = api
        self.config = config
        self.calculator = ProfitCalculator(config)
        self.fee_calculator = FeeCalculator(config)
        self.signal_filter = SignalFilter(config)
        self.scorer = SignalScorer()
        self.profit_analyzer = ProfitAnalyzer(config)
        self.semaphore = asyncio.Semaphore(5)
        
        # Кэш для истории funding (чтобы не делать 150 запросов)
        self._funding_history_cache = {}
        
        # Кэш для отправленных сигналов
        self._sent_signals = {}
        
    async def scan(self) -> List[Dict[str, Any]]:
        """
        Сканирование ТОЛЬКО положительного funding
        """
        logger.info("🔍 Начало сканирования (ТОЛЬКО положительный funding)")
        start_time = datetime.now()
        
        # Сбрасываем статистику фильтра
        self.signal_filter.reset_stats()
        
        try:
            # Получаем данные по ВСЕМ фьючерсам ОДНИМ запросом
            all_tickers = await self.api.get_all_tickers_batch()
            
            if not all_tickers:
                logger.warning("⚠️ Не удалось получить данные по фьючерсам")
                return []
                
            logger.info(f"📊 Получены данные по {len(all_tickers)} фьючерсам")
            
            # Фильтруем ТОЛЬКО положительный funding
            candidates = []
            search_window_seconds = self.config.SEARCH_WINDOW * 60  # 90 минут
            
            for symbol, ticker in all_tickers.items():
                funding_rate = ticker.get('funding_rate', 0)
                
                # ТОЛЬКО ПОЛОЖИТЕЛЬНЫЙ FUNDING
                if funding_rate <= 0:
                    continue
                    
                # Проверяем время до funding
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
                
                # Ищем за 90 минут до funding
                if time_until > search_window_seconds:
                    continue
                    
                # Кандидат прошел первичную проверку
                candidates.append({
                    'symbol': symbol,
                    'funding_rate': funding_rate,
                    'volume': ticker.get('turnover_24h', 0),
                    'open_interest': ticker.get('open_interest', 0),
                    'time_until': time_until,
                    'funding_time': next_funding,
                    'ticker_data': ticker,
                })
                
            logger.info(f"📊 Найдено {len(candidates)} кандидатов с положительным funding")
            
            if not candidates:
                logger.info("✅ Нет кандидатов с положительным funding")
                self.signal_filter.print_stats()
                return []
                
            # Получаем историю funding ДЛЯ ВСЕХ кандидатов ОДНИМ ЗАПРОСОМ (оптимизация)
            # Сначала проверяем кэш
            symbols_to_fetch = [c['symbol'] for c in candidates if c['symbol'] not in self._funding_history_cache]
            
            if symbols_to_fetch:
                logger.info(f"📊 Получаем историю funding для {len(symbols_to_fetch)} монет...")
                # Получаем историю для всех кандидатов (с ограничением)
                for symbol in symbols_to_fetch[:20]:  # Ограничиваем 20 монетами для скорости
                    try:
                        history = await self.api.get_funding_history(symbol, 5)
                        self._funding_history_cache[symbol] = history
                        await asyncio.sleep(0.1)  # Небольшая задержка
                    except Exception as e:
                        logger.debug(f"Ошибка получения истории для {symbol}: {e}")
                        self._funding_history_cache[symbol] = []
            
            # Детальный анализ кандидатов
            signals = []
            
            for candidate in candidates:
                # Добавляем историю из кэша
                candidate['funding_history'] = self._funding_history_cache.get(candidate['symbol'], [])
                result = await self._analyze_candidate(candidate)
                if result:
                    # Проверяем, не отправляли ли уже такой сигнал
                    if not self._is_duplicate(result):
                        signals.append(result)
                    
            # Выводим статистику фильтрации
            self.signal_filter.print_stats()
            
            # Сортируем по рейтингу
            signals.sort(key=lambda x: x['score'], reverse=True)
            top_signals = signals[:self.config.TOP_SIGNALS]
            
            elapsed = (datetime.now() - start_time).total_seconds()
            logger.info(f"✅ Найдено {len(top_signals)} сигналов из {len(signals)} за {elapsed:.1f} сек")
            
            return top_signals
            
        except Exception as e:
            logger.error(f"Ошибка при сканировании: {e}")
            return []
            
    def _is_duplicate(self, signal: Dict[str, Any]) -> bool:
        """
        Проверка на дублирование сигнала
        """
        symbol = signal['symbol']
        current_time = datetime.now()
        funding_rate = signal['funding_rate']
        
        if symbol in self._sent_signals:
            last_data = self._sent_signals[symbol]
            time_diff = (current_time - last_data['time']).total_seconds()
            
            # Если прошло меньше 2 минут и funding почти не изменился - дубликат
            if time_diff < 120:
                if abs(funding_rate - last_data['funding_rate']) < 0.0001:
                    return True
                    
        self._sent_signals[symbol] = {
            'funding_rate': funding_rate,
            'time': current_time
        }
        return False
        
    async def _analyze_candidate(self, candidate: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """
        Детальный анализ кандидата
        """
        symbol = candidate['symbol']
        
        try:
            # Получаем spot цену
            spot_price = await self.api.get_spot_price(symbol)
            
            ticker_data = candidate['ticker_data']
            futures_price = ticker_data.get('last_price', 0)
            
            if not spot_price or not futures_price or futures_price == 0:
                return None
                
            # Расчет спреда
            spread = (futures_price - spot_price) / spot_price if spot_price > 0 else 0
            
            # Проверяем спред
            if abs(spread) > self.config.MAX_SPREAD:
                return None
                
            # Расчет проскальзывания
            slippage = await self.api.calculate_slippage(
                symbol=symbol,
                amount=self.config.CAPITAL / spot_price if spot_price > 0 else 0,
                side='buy'
            )
            
            if slippage > self.config.MAX_SLIPPAGE:
                return None
                
            # Комиссии
            fees = self.fee_calculator.calculate_all_fees(symbol)
            
            # Расчет прибыли
            profit_analysis = self.profit_analyzer.calculate_net_profit(
                symbol=symbol,
                funding_rate=candidate['funding_rate'],
                capital=self.config.CAPITAL,
                spot_price=spot_price,
                futures_price=futures_price,
                fees=fees,
                slippage=slippage,
                leverage=1
            )
            
            # Проверяем минимальную прибыль
            if profit_analysis['net_profit'] < self.config.MIN_NET_PROFIT:
                return None
                
            # Анализ тренда funding
            funding_trend = self._analyze_funding_trend(candidate.get('funding_history', []))
            
            # Расчет OI score
            oi_score = self._calculate_oi_score(candidate['open_interest'])
            
            # Формируем результат
            result = {
                'symbol': symbol,
                'timestamp': datetime.now().isoformat(),
                'spot_price': spot_price,
                'futures_price': futures_price,
                'funding_rate': candidate['funding_rate'],
                'funding_time': candidate['funding_time'],
                'time_until': candidate['time_until'],
                'time_until_minutes': candidate['time_until'] / 60,
                'volume': candidate['volume'],
                'open_interest': candidate['open_interest'],
                'spread': spread,
                'spread_percent': spread * 100,
                'slippage': slippage,
                'capital': self.config.CAPITAL,
                'gross_profit': profit_analysis['gross_funding_profit'],
                'total_fees': profit_analysis['total_fees'],
                'fees_breakdown': fees,
                'slippage_cost': profit_analysis['slippage_cost'],
                'net_profit': profit_analysis['net_profit'],
                'profit_percentage': profit_analysis['profit_percentage'],
                'apr': profit_analysis['apr'],
                'funding_trend': funding_trend,
                'oi_score': oi_score
            }
            
            # Добавляем рейтинг
            result['score'] = self.scorer.calculate_score_with_trend(result, funding_trend, oi_score)
            result['grade'] = self.scorer.get_grade(result['score'])
            result['recommendation'] = self.scorer.get_recommendation_with_trend(result, funding_trend)
            
            return result
            
        except Exception as e:
            logger.debug(f"Ошибка анализа {symbol}: {e}")
            return None
            
    def _analyze_funding_trend(self, funding_history: List[Dict]) -> Dict[str, Any]:
        """
        Анализ тренда funding rate
        """
        if not funding_history or len(funding_history) < 3:
            return {
                'trend': 'unknown',
                'strength': 0,
                'description': 'Недостаточно данных',
                'is_positive': False
            }
            
        recent = funding_history[:5]
        rates = [item['funding_rate'] for item in recent]
        
        if len(rates) >= 3:
            first_avg = sum(rates[-3:]) / 3
            last_rate = rates[0]
            
            change = last_rate - first_avg
            change_percent = (change / first_avg * 100) if first_avg != 0 else 0
            
            if change > 0.0001:
                trend = 'up'
                strength = min(abs(change_percent) / 10, 100)
                description = f'📈 Funding растет (+{change_percent:.1f}%)'
                is_positive = True
            elif change < -0.0001:
                trend = 'down'
                strength = min(abs(change_percent) / 10, 100)
                description = f'📉 Funding падает ({change_percent:.1f}%)'
                is_positive = False
            else:
                trend = 'stable'
                strength = 50
                description = '➡️ Funding стабилен'
                is_positive = False
                
            return {
                'trend': trend,
                'strength': strength,
                'description': description,
                'is_positive': is_positive,
                'change': change,
                'change_percent': change_percent,
                'current_rate': rates[0] if rates else 0,
                'avg_rate': first_avg,
            }
            
        return {
            'trend': 'unknown',
            'strength': 0,
            'description': 'Недостаточно данных',
            'is_positive': False
        }
        
    def _calculate_oi_score(self, open_interest: float) -> int:
        """
        Расчет OI score на основе весов
        """
        weights = self.config.OI_WEIGHTS
        
        for threshold, score in weights.items():
            if open_interest >= threshold:
                return score
                
        return 20