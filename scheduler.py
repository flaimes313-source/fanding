# scheduler.py
import asyncio
from datetime import datetime, timedelta
from typing import Dict, Any, List, Optional
from api.bybit import BybitAPI
from scanner.funding_scanner import FundingScanner
from notifications.telegram import TelegramNotifier
from database import Database
from storage.history import HistoryManager
from storage.positions import PositionManager
from config import Config
from logger import setup_logger

logger = setup_logger(__name__)

class Scheduler:
    """Планировщик задач с множественными уведомлениями"""
    
    def __init__(self, db: Database, telegram: TelegramNotifier):
        self.db = db
        self.telegram = telegram
        self.config = Config.load()
        self.api = BybitAPI(self.config)
        self.scanner = FundingScanner(self.api, self.config)
        self.history_manager = None
        self.position_manager = None
        self.is_running = False
        self.scan_count = 0
        self.total_signals = 0
        
        # Кэш для отслеживания отправленных уведомлений
        self._sent_notifications = {}  # symbol -> {last_sent_time, last_funding_rate}
        self._signal_cache = {}  # symbol -> signal_data
        
        # Временные интервалы для уведомлений (в минутах)
        self.notification_times = [30, 15, 10, 5, 2, 0.5]  # 30 мин, 15, 10, 5, 2, 30 сек
        
        # Время последнего статуса
        self._last_status_time = None
        self._start_time = None
        
    async def start(self):
        """Запуск сканирования"""
        logger.info("🔄 Запуск сканирования (ТОЛЬКО положительный funding)")
        logger.info(f"📊 Окно поиска: {self.config.SEARCH_WINDOW} минут до funding")
        logger.info(f"⏰ Уведомления: {', '.join([str(t) + 'мин' for t in self.notification_times])}")
        
        # Инициализация API
        if not await self.api.initialize():
            logger.error("❌ Не удалось инициализировать публичное API Bybit")
            return
            
        self.is_running = True
        self.scan_count = 0
        self._start_time = datetime.now()
        
        try:
            while self.is_running:
                scan_start = datetime.now()
                
                # Сканирование
                signals = await self.scanner.scan()
                self.scan_count += 1
                self.total_signals += len(signals)
                
                # Обработка сигналов
                for signal in signals:
                    await self._process_signal(signal)
                    
                # Обновляем кэш сигналов
                await self._update_signal_cache(signals)
                
                # Очищаем старые записи из кэша
                self._cleanup_cache()
                
                elapsed = (datetime.now() - scan_start).total_seconds()
                logger.info(f"✅ Сканирование #{self.scan_count} завершено за {elapsed:.1f} сек. Найдено сигналов: {len(signals)}")
                
                # Отправка статуса каждые 30 сканирований (~15 минут)
                if self.scan_count % 30 == 0:
                    await self._send_status()
                    
                # Отправка сводки каждый час
                if self.scan_count % 120 == 0:  # 120 сканирований * 30 сек = 1 час
                    await self._send_hourly_summary()
                    
                # Ждем до следующего сканирования
                await asyncio.sleep(self.config.SCAN_INTERVAL)
                
        except KeyboardInterrupt:
            logger.info("👋 Остановка сканирования по запросу")
        except Exception as e:
            logger.error(f"❌ Ошибка в планировщике: {e}")
            import traceback
            traceback.print_exc()
        finally:
            await self.api.close()
            
    async def _process_signal(self, signal: Dict[str, Any]):
        """
        Обработка найденного сигнала с множественными уведомлениями
        
        Args:
            signal: Данные сигнала
        """
        try:
            symbol = signal['symbol']
            time_until = signal.get('time_until', 0)
            minutes_until = time_until / 60
            funding_rate = signal.get('funding_rate', 0)
            
            # Сохраняем сигнал в БД
            signal_id = await self.db.save_signal(signal)
            signal['id'] = signal_id
            
            # Сохраняем в историю
            if self.history_manager:
                await self.history_manager.save_signal_history(signal)
                
            # Сохраняем в кэш
            self._signal_cache[symbol] = {
                'signal': signal,
                'last_update': datetime.now(),
                'first_seen': self._signal_cache.get(symbol, {}).get('first_seen', datetime.now())
            }
            
            # Проверяем, нужно ли отправить уведомление
            should_send, notification_type = self._should_send_notification(symbol, minutes_until, funding_rate)
            
            if should_send:
                # Добавляем тип уведомления в сигнал
                signal['notification_type'] = notification_type
                signal['time_label'] = self._get_time_label(minutes_until)
                
                # Отправляем в Telegram
                await self.telegram.send_signal(signal)
                
                # Обновляем время последнего уведомления
                self._sent_notifications[symbol] = {
                    'last_sent': datetime.now(),
                    'funding_rate': funding_rate,
                    'minutes_until': minutes_until,
                    'notification_type': notification_type
                }
                
                logger.info(f"📤 Отправлено уведомление для {symbol} ({notification_type})")
                
        except Exception as e:
            logger.error(f"❌ Ошибка обработки сигнала: {e}")
            
    def _should_send_notification(self, 
                                  symbol: str, 
                                  minutes_until: float, 
                                  funding_rate: float) -> tuple:
        """
        Проверка, нужно ли отправить уведомление
        
        Args:
            symbol: Символ монеты
            minutes_until: Минут до funding
            funding_rate: Текущий funding rate
            
        Returns:
            (should_send, notification_type)
        """
        # Проверяем, есть ли сигнал в кэше
        if symbol not in self._signal_cache:
            return True, 'first'  # Первый сигнал - всегда отправляем
            
        # Проверяем, не отправляли ли уже уведомление для этого времени
        if symbol in self._sent_notifications:
            last_data = self._sent_notifications[symbol]
            last_minutes = last_data.get('minutes_until', 0)
            last_funding = last_data.get('funding_rate', 0)
            
            # Если funding сильно изменился (> 20%) - отправляем
            if last_funding > 0:
                change_percent = abs((funding_rate - last_funding) / last_funding * 100)
                if change_percent > 20:
                    return True, 'change'
                    
            # Проверяем временные интервалы
            for nt in self.notification_times:
                # Если время до funding совпадает с интервалом (± 30 секунд)
                if abs(minutes_until - nt) < 0.5:  # 30 секунд
                    # Проверяем, не отправляли ли уже на этом интервале
                    if abs(last_minutes - nt) > 0.5:
                        return True, f'{int(nt)}min'
                        
        # Если сигнал новый или funding сильно изменился
        return False, None
        
    def _get_time_label(self, minutes_until: float) -> str:
        """Получение текстовой метки времени"""
        if minutes_until >= 30:
            return '⏰ 30 минут до funding'
        elif minutes_until >= 15:
            return '⏰ 15 минут до funding'
        elif minutes_until >= 10:
            return '⏰ 10 минут до funding'
        elif minutes_until >= 5:
            return '⏰ 5 минут до funding'
        elif minutes_until >= 2:
            return '⏰ 2 минуты до funding'
        elif minutes_until >= 0.5:
            return '⏰ 30 секунд до funding'
        else:
            return '⏰ СКОРО FUNDING!'
            
    async def _update_signal_cache(self, signals: List[Dict[str, Any]]):
        """Обновление кэша сигналов"""
        current_symbols = [s['symbol'] for s in signals]
        
        # Удаляем символы, которых больше нет в сигналах
        for symbol in list(self._signal_cache.keys()):
            if symbol not in current_symbols:
                # Если сигнал пропал, но до funding еще есть время - возможно ошибка
                cached = self._signal_cache.get(symbol)
                if cached:
                    time_until = cached['signal'].get('time_until', 0)
                    if time_until > 60:  # Больше минуты
                        # Оставляем в кэше еще на 2 сканирования
                        if cached.get('miss_count', 0) < 2:
                            cached['miss_count'] = cached.get('miss_count', 0) + 1
                            continue
                del self._signal_cache[symbol]
                
    def _cleanup_cache(self):
        """Очистка старого кэша"""
        now = datetime.now()
        
        # Удаляем записи старше 1 часа
        for symbol in list(self._signal_cache.keys()):
            data = self._signal_cache.get(symbol)
            if data:
                age = (now - data.get('last_update', now)).total_seconds()
                if age > 3600:  # 1 час
                    del self._signal_cache[symbol]
                    
        # Удаляем старые уведомления
        for symbol in list(self._sent_notifications.keys()):
            data = self._sent_notifications.get(symbol)
            if data:
                age = (now - data.get('last_sent', now)).total_seconds()
                if age > 3600:  # 1 час
                    del self._sent_notifications[symbol]
                    
    async def _send_status(self):
        """Отправка статуса работы бота"""
        try:
            uptime = self._get_uptime()
            
            # Получаем активные сигналы
            active_signals = len(self._signal_cache)
            
            # Получаем метрики из истории
            metrics = {}
            if self.history_manager:
                metrics = await self.history_manager.get_performance_metrics(7)
                
            status = (
                f"📊 <b>Статус сканирования</b>\n\n"
                f"🔄 Сканирований: {self.scan_count}\n"
                f"📈 Найдено сигналов: {self.total_signals}\n"
                f"📊 Активных сигналов: {active_signals}\n"
                f"⏱ Активен: {uptime}\n"
                f"💰 Капитал: ${self.config.CAPITAL:,.0f}\n"
                f"📊 Окно поиска: {self.config.SEARCH_WINDOW} мин\n\n"
                f"<b>За последние 7 дней:</b>\n"
                f"• Сигналов: {metrics.get('total_signals', 0)}\n"
                f"• Прибыльных: {metrics.get('profitable', 0)}\n"
                f"• Win Rate: {metrics.get('win_rate', 0):.1f}%\n"
                f"• Общая прибыль: ${metrics.get('total_profit', 0):.2f}"
            )
            await self.telegram.send_alert(status, "info")
            
            # Отправляем список активных сигналов
            if active_signals > 0:
                await self._send_active_signals()
                
        except Exception as e:
            logger.error(f"Ошибка отправки статуса: {e}")
            
    async def _send_active_signals(self):
        """Отправка списка активных сигналов"""
        try:
            if not self._signal_cache:
                return
                
            message = "📊 <b>Активные сигналы:</b>\n\n"
            
            for symbol, data in list(self._signal_cache.items())[:5]:
                signal = data.get('signal', {})
                time_until = signal.get('time_until', 0)
                minutes = int(time_until // 60)
                funding = signal.get('funding_rate', 0) * 100
                score = signal.get('score', 0)
                
                message += (
                    f"• <b>{symbol}</b>\n"
                    f"  Funding: +{funding:.2f}%\n"
                    f"  До funding: {minutes} мин\n"
                    f"  Рейтинг: {score}/100\n\n"
                )
                
            await self.telegram.send_alert(message, "info")
            
        except Exception as e:
            logger.error(f"Ошибка отправки активных сигналов: {e}")
            
    async def _send_hourly_summary(self):
        """Отправка часовой сводки"""
        try:
            # Получаем сигналы за последний час
            signals = []
            if self.history_manager:
                signals = await self.history_manager.get_signal_history(days=0, limit=100)
                
            if not signals:
                return
                
            # Фильтруем за последний час
            one_hour_ago = datetime.now() - timedelta(hours=1)
            recent = [s for s in signals if datetime.fromisoformat(s['timestamp']) > one_hour_ago]
            
            if not recent:
                return
                
            profitable = [s for s in recent if s.get('success') == True]
            total_profit = sum(s.get('net_profit', 0) for s in recent)
            
            message = (
                f"📊 <b>Часовая сводка</b>\n\n"
                f"⏰ За последний час:\n"
                f"• Найдено сигналов: {len(recent)}\n"
                f"• Прибыльных: {len(profitable)}\n"
                f"• Общая прибыль: ${total_profit:.2f}\n"
                f"• Win Rate: {(len(profitable)/len(recent)*100) if recent else 0:.1f}%\n"
            )
            
            # Добавляем лучший сигнал
            if recent:
                best = max(recent, key=lambda x: x.get('net_profit', 0))
                message += (
                    f"\n🏆 Лучший сигнал:\n"
                    f"• {best['symbol']} - ${best.get('net_profit', 0):.2f}"
                )
                
            await self.telegram.send_alert(message, "info")
            
        except Exception as e:
            logger.error(f"Ошибка отправки часовой сводки: {e}")
            
    def _get_uptime(self) -> str:
        """Получение времени работы бота"""
        if not self._start_time:
            self._start_time = datetime.now()
            
        uptime = datetime.now() - self._start_time
        hours = uptime.seconds // 3600
        minutes = (uptime.seconds % 3600) // 60
        days = uptime.days
        
        if days > 0:
            return f"{days}д {hours}ч {minutes}м"
        elif hours > 0:
            return f"{hours}ч {minutes}м"
        else:
            return f"{minutes}м"
            
    async def stop(self):
        """Остановка планировщика"""
        self.is_running = False
        logger.info("⏹️ Остановка планировщика...")
        await self.api.close()
        logger.info("✅ Планировщик остановлен")