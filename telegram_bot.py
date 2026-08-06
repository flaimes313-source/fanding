# telegram_bot.py
import asyncio
from typing import Optional, Dict, Any
from datetime import datetime
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.constants import ParseMode
from telegram.ext import Application, CommandHandler, CallbackQueryHandler, ContextTypes
from notifications.telegram import TelegramNotifier
from database import Database
from storage.history import HistoryManager
from storage.positions import PositionManager
from config import Config
from logger import setup_logger

logger = setup_logger(__name__)

class TelegramBot:
    """Telegram бот для управления и мониторинга"""
    
    def __init__(self):
        self.config = Config.load()
        self.application = None
        self.db = None
        self.history_manager = None
        self.position_manager = None
        self.notifier = None
        self.scheduler = None
        self.is_running = False
        self.scanning_status = False
        
    async def initialize_bot_only(self):
        """Инициализация бота без запуска поллинга"""
        if not self.config.TELEGRAM_BOT_TOKEN:
            logger.warning("⚠️ Telegram токен не найден")
            return False
            
        try:
            self.application = Application.builder().token(
                self.config.TELEGRAM_BOT_TOKEN
            ).build()
            
            # Регистрация команд
            self.application.add_handler(CommandHandler("start", self.start_command))
            self.application.add_handler(CommandHandler("stats", self.stats_command))
            self.application.add_handler(CommandHandler("status", self.status_command))
            self.application.add_handler(CommandHandler("settings", self.settings_command))
            self.application.add_handler(CommandHandler("top", self.top_command))
            self.application.add_handler(CommandHandler("history", self.history_command))
            self.application.add_handler(CommandHandler("symbol", self.symbol_command))
            self.application.add_handler(CommandHandler("export", self.export_command))
            self.application.add_handler(CommandHandler("help", self.help_command))
            
            # Команды управления
            self.application.add_handler(CommandHandler("scan_start", self.scan_start_command))
            self.application.add_handler(CommandHandler("scan_stop", self.scan_stop_command))
            self.application.add_handler(CommandHandler("scan_status", self.scan_status_command))
            
            # ТЕСТОВАЯ КОМАНДА ДЛЯ ПРОВЕРКИ FUNDING
            self.application.add_handler(CommandHandler("test_funding", self.test_funding_command))
            
            self.application.add_handler(CallbackQueryHandler(self.button_callback))
            
            logger.info("✅ Telegram бот инициализирован")
            return True
            
        except Exception as e:
            logger.error(f"❌ Ошибка инициализации Telegram бота: {e}")
            return False
            
    async def start_polling(self):
        """Запуск поллинга"""
        if self.application and not self.is_running:
            try:
                self.is_running = True
                await self.application.initialize()
                await self.application.start()
                await self.application.updater.start_polling()
                logger.info("✅ Telegram бот запущен (поллинг)")
            except Exception as e:
                logger.error(f"❌ Ошибка запуска поллинга: {e}")
                self.is_running = False
                
    # ============ ТЕСТОВАЯ КОМАНДА ============
    
    async def test_funding_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """
        Команда /test_funding - тест получения funding rate
        Проверяет, правильно ли бот получает funding rate от API Bybit
        """
        try:
            await update.message.reply_text("⏳ Проверка получения funding rate...")
            
            # Проверяем популярные монеты
            symbols = ['BTCUSDT', 'ETHUSDT', 'SOLUSDT', 'DOGEUSDT', 'XRPUSDT', 'ADAUSDT']
            
            message = "🔍 <b>ТЕСТ ПОЛУЧЕНИЯ FUNDING RATE</b>\n\n"
            message += "Проверка полей fundingRate из API Bybit:\n\n"
            
            total_positive = 0
            total_zero = 0
            
            for symbol in symbols:
                try:
                    # Получаем данные через API
                    ticker = await self.scheduler.api.get_ticker(symbol)
                    
                    if ticker:
                        funding_rate = ticker.get('funding_rate', 0)
                        last_price = ticker.get('last_price', 0)
                        volume = ticker.get('turnover_24h', 0)
                        
                        if funding_rate > 0:
                            status = "🟢"
                            total_positive += 1
                        elif funding_rate < 0:
                            status = "🔴"
                            total_positive += 1
                        else:
                            status = "⚪"
                            total_zero += 1
                            
                        message += (
                            f"{status} <b>{symbol}</b>\n"
                            f"   Funding: <b>{funding_rate:.6f}</b> ({funding_rate*100:.4f}%)\n"
                            f"   Цена: ${last_price:,.2f}\n"
                            f"   Объем: {volume:,.0f}\n\n"
                        )
                    else:
                        message += f"❌ <b>{symbol}</b> - Нет данных\n\n"
                        total_zero += 1
                        
                except Exception as e:
                    message += f"❌ <b>{symbol}</b> - Ошибка: {str(e)[:50]}\n\n"
                    total_zero += 1
                    
            # Добавляем статистику
            message += "-" * 30 + "\n"
            message += f"📊 <b>Итог:</b>\n"
            message += f"   С положительным funding: {total_positive}\n"
            message += f"   С нулевым funding: {total_zero}\n"
            message += f"   Всего проверено: {len(symbols)}\n\n"
            
            if total_zero == len(symbols):
                message += "⚠️ <b>ВНИМАНИЕ!</b> Все монеты показывают funding = 0.\n"
                message += "Это может означать проблему с API или парсингом.\n"
                message += "Проверьте логи для деталей."
            elif total_positive > 0:
                message += "✅ <b>OK!</b> Funding rate получается корректно.\n"
                message += "Бот должен находить сигналы."
                
            await update.message.reply_text(message, parse_mode=ParseMode.HTML)
            
        except Exception as e:
            logger.error(f"Ошибка в test_funding: {e}")
            await update.message.reply_text(
                f"❌ <b>Ошибка тестирования</b>\n\n{str(e)}",
                parse_mode=ParseMode.HTML
            )
                
    # ============ КОМАНДЫ УПРАВЛЕНИЯ ============
    
    async def scan_start_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Команда /scan_start - запуск сканирования"""
        if update.callback_query:
            query = update.callback_query
            await query.answer()
            chat_id = query.message.chat_id
            send_func = query.message.reply_text
        else:
            chat_id = update.effective_chat.id
            send_func = update.message.reply_text
            
        if not self.scheduler:
            await send_func("❌ Планировщик не инициализирован")
            return
            
        if self.scheduler.is_running:
            await send_func(
                "🔄 <b>Сканирование УЖЕ запущено</b>\n\n"
                "Бот уже сканирует рынок в поиске сигналов.\n"
                "Для остановки используйте /scan_stop",
                parse_mode=ParseMode.HTML
            )
            return
            
        await send_func(
            "🚀 <b>Запуск сканирования...</b>\n\n"
            "Бот начинает сканирование funding rate.\n"
            "Ожидайте сигналы в этом чате.",
            parse_mode=ParseMode.HTML
        )
        
        asyncio.create_task(self._run_scanner())
        
    async def _run_scanner(self):
        """Запуск сканера в фоновом режиме"""
        try:
            if self.notifier:
                await self.notifier.send_alert(
                    "🟢 <b>СКАНИРОВАНИЕ ЗАПУЩЕНО</b>\n\n"
                    f"📊 Окно поиска: {self.config.SEARCH_WINDOW} минут\n"
                    f"💰 Капитал: ${self.config.CAPITAL:,.0f}\n"
                    f"⏱ Интервал: {self.config.SCAN_INTERVAL} сек\n\n"
                    "Бот ищет положительный funding rate.\n"
                    "Сигналы будут появляться здесь.",
                    "success"
                )
            
            await self.scheduler.start()
            
        except Exception as e:
            logger.error(f"Ошибка запуска сканера: {e}")
            if self.notifier:
                await self.notifier.send_alert(
                    f"❌ <b>ОШИБКА ЗАПУСКА</b>\n\n{str(e)}",
                    "error"
                )
                
    async def scan_stop_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Команда /scan_stop - остановка сканирования"""
        if update.callback_query:
            query = update.callback_query
            await query.answer()
            send_func = query.message.reply_text
        else:
            send_func = update.message.reply_text
            
        if not self.scheduler:
            await send_func("❌ Планировщик не инициализирован")
            return
            
        if not self.scheduler.is_running:
            await send_func(
                "⏹️ <b>Сканирование НЕ запущено</b>\n\n"
                "Бот в данный момент не сканирует рынок.\n"
                "Для запуска используйте /scan_start",
                parse_mode=ParseMode.HTML
            )
            return
            
        await send_func(
            "⏹️ <b>Остановка сканирования...</b>\n\n"
            "Бот завершает текущее сканирование.",
            parse_mode=ParseMode.HTML
        )
        
        await self.scheduler.stop()
        
        if self.notifier:
            await self.notifier.send_alert(
                "🔴 <b>СКАНИРОВАНИЕ ОСТАНОВЛЕНО</b>\n\n"
                f"📊 Всего сканирований: {self.scheduler.scan_count}\n"
                f"📈 Найдено сигналов: {self.scheduler.total_signals}\n"
                f"⏱ Время работы: {self.scheduler._get_uptime()}\n\n"
                "Для запуска используйте /scan_start",
                "warning"
            )
            
    async def scan_status_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Команда /scan_status - статус сканирования"""
        if update.callback_query:
            query = update.callback_query
            await query.answer()
            send_func = query.message.reply_text
        else:
            send_func = update.message.reply_text
            
        if not self.scheduler:
            await send_func("❌ Планировщик не инициализирован")
            return
            
        status = "🟢 ЗАПУЩЕНО" if self.scheduler.is_running else "🔴 ОСТАНОВЛЕНО"
        
        active_signals = len(self.scheduler._signal_cache) if hasattr(self.scheduler, '_signal_cache') else 0
        
        next_funding_msg = "Нет активных сигналов"
        if active_signals > 0:
            min_time = float('inf')
            best_symbol = ""
            for symbol, data in self.scheduler._signal_cache.items():
                time_until = data.get('signal', {}).get('time_until', float('inf'))
                if time_until < min_time:
                    min_time = time_until
                    best_symbol = symbol
            if min_time != float('inf'):
                minutes = int(min_time // 60)
                seconds = int(min_time % 60)
                next_funding_msg = f"{best_symbol} через {minutes} мин {seconds} сек"
                
        message = (
            f"📊 <b>СТАТУС СКАНИРОВАНИЯ</b>\n\n"
            f"Статус: {status}\n"
            f"Сканирований: {self.scheduler.scan_count}\n"
            f"Найдено сигналов: {self.scheduler.total_signals}\n"
            f"Активных сигналов: {active_signals}\n"
            f"Ближайший funding: {next_funding_msg}\n"
            f"⏱ Время работы: {self.scheduler._get_uptime()}\n\n"
            f"<b>Настройки:</b>\n"
            f"Окно поиска: {self.config.SEARCH_WINDOW} мин\n"
            f"Интервал: {self.config.SCAN_INTERVAL} сек\n"
            f"Капитал: ${self.config.CAPITAL:,.0f}\n"
            f"Min Volume: {self.config.MIN_VOLUME:,.0f}\n"
            f"Max Spread: {self.config.MAX_SPREAD*100:.2f}%\n\n"
            f"<b>Команды:</b>\n"
            "/scan_start - Запустить сканирование\n"
            "/scan_stop - Остановить сканирование\n"
            "/scan_status - Этот статус\n"
            "/test_funding - Проверить funding rate"
        )
        
        await send_func(message, parse_mode=ParseMode.HTML)
        
    # ============ СТАНДАРТНЫЕ КОМАНДЫ ============
    
    async def start_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Команда /start - главное меню"""
        keyboard = [
            [
                InlineKeyboardButton("🚀 Запустить", callback_data="scan_start"),
                InlineKeyboardButton("⏹️ Остановить", callback_data="scan_stop")
            ],
            [
                InlineKeyboardButton("📊 Статус", callback_data="scan_status"),
                InlineKeyboardButton("📈 Топ сигналов", callback_data="top")
            ],
            [
                InlineKeyboardButton("📊 Статистика", callback_data="stats"),
                InlineKeyboardButton("📜 История", callback_data="history")
            ],
            [
                InlineKeyboardButton("📤 Экспорт", callback_data="export"),
                InlineKeyboardButton("⚙️ Настройки", callback_data="settings")
            ],
            [
                InlineKeyboardButton("🔍 Тест Funding", callback_data="test_funding"),
                InlineKeyboardButton("ℹ️ Помощь", callback_data="help")
            ]
        ]
        reply_markup = InlineKeyboardMarkup(keyboard)
        
        status = "🟢 Запущено" if self.scheduler and self.scheduler.is_running else "🔴 Остановлено"
        
        message = (
            "🚀 <b>Funding Bot для Bybit</b>\n\n"
            "Бот сканирует положительный funding rate на Bybit\n"
            "и отправляет сигналы для арбитража.\n\n"
            f"📊 <b>Статус:</b> {status}\n"
            f"💰 <b>Капитал:</b> ${self.config.CAPITAL:,.0f}\n"
            f"⏱ <b>Интервал:</b> {self.config.SCAN_INTERVAL} сек\n\n"
            "<b>Доступные команды:</b>\n"
            "/scan_start - Запустить сканирование\n"
            "/scan_stop - Остановить сканирование\n"
            "/scan_status - Статус сканирования\n"
            "/test_funding - Проверить funding rate\n"
            "/stats - Статистика за 30 дней\n"
            "/top - Топ сигналов\n"
            "/history - История сигналов\n"
            "/symbol SYMBOL - История по символу\n"
            "/export - Экспорт истории в CSV\n"
            "/settings - Настройки\n"
            "/help - Помощь"
        )
        
        await update.message.reply_text(message, parse_mode=ParseMode.HTML, reply_markup=reply_markup)
        
    async def stats_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Команда /stats - статистика"""
        if not self.db:
            await update.message.reply_text("❌ База данных недоступна")
            return
            
        try:
            await update.message.reply_text("⏳ Загрузка статистики...")
            
            stats = await self.db.get_statistics(30)
            
            metrics = {}
            if self.history_manager:
                metrics = await self.history_manager.get_performance_metrics(30)
                
            message = (
                f"📊 <b>Статистика за 30 дней</b>\n\n"
                f"📊 <b>Общая статистика:</b>\n"
                f"• Найдено сигналов: <b>{stats['total_signals']}</b>\n"
                f"• Прибыльных: <b>{stats['profitable']}</b>\n"
                f"• Win Rate: <b>{stats['win_rate']:.1f}%</b>\n\n"
                f"💰 <b>Финансовые показатели:</b>\n"
                f"• Общая прибыль: <b>${metrics.get('total_profit', 0):.2f}</b>\n"
                f"• Средняя прибыль: <b>${stats['avg_profit']:.2f}</b>\n"
                f"• Лучший результат: <b>${stats['max_profit']:.2f}</b>\n"
                f"• Худший результат: <b>${stats['min_profit']:.2f}</b>\n\n"
                f"📈 <b>Дополнительные метрики:</b>\n"
                f"• Коэффициент Шарпа: <b>{metrics.get('sharpe_ratio', 0):.2f}</b>\n"
                f"• Макс. просадка: <b>{metrics.get('max_drawdown', 0):.1f}%</b>"
            )
            
            await update.message.reply_text(message, parse_mode=ParseMode.HTML)
            
        except Exception as e:
            logger.error(f"Ошибка получения статистики: {e}")
            await update.message.reply_text("❌ Ошибка получения статистики")
            
    async def top_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Команда /top - топ сигналов"""
        if not self.db:
            await update.message.reply_text("❌ База данных недоступна")
            return
            
        try:
            await update.message.reply_text("⏳ Загрузка топа...")
            
            top = await self.db.get_top_performers(10)
            
            top_symbols = []
            if self.history_manager:
                top_symbols = await self.history_manager.get_top_symbols(days=30, limit=10)
                
            if not top and not top_symbols:
                await update.message.reply_text("📊 Нет данных о сигналах")
                return
                
            message = "🏆 <b>Топ сигналов</b>\n\n"
            
            if top:
                message += "<b>По отдельным сигналам:</b>\n"
                for i, signal in enumerate(top[:5], 1):
                    message += (
                        f"{i}. <b>{signal['symbol']}</b>\n"
                        f"   Прибыль: <b>${signal['net_profit']:.2f}</b>\n"
                        f"   Рейтинг: {signal['score']}/100\n\n"
                    )
                    
            if top_symbols:
                message += "<b>По символам (суммарно):</b>\n"
                for i, symbol in enumerate(top_symbols[:5], 1):
                    message += (
                        f"{i}. <b>{symbol['symbol']}</b>\n"
                        f"   Всего: {symbol['total_signals']}\n"
                        f"   Прибыль: <b>${symbol['total_profit']:.2f}</b>\n"
                        f"   Win Rate: {symbol['win_rate']:.1f}%\n\n"
                    )
                
            await update.message.reply_text(message, parse_mode=ParseMode.HTML)
            
        except Exception as e:
            logger.error(f"Ошибка получения топа: {e}")
            await update.message.reply_text("❌ Ошибка получения данных")
            
    async def history_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Команда /history - история сигналов"""
        if not self.history_manager:
            await update.message.reply_text("❌ Менеджер истории недоступен")
            return
            
        try:
            await update.message.reply_text("⏳ Загрузка истории...")
            
            history = await self.history_manager.get_signal_history(days=7, limit=20)
            
            if not history:
                await update.message.reply_text("📊 Нет данных в истории")
                return
                
            message = "📜 <b>Последние 20 сигналов</b>\n\n"
            
            for i, signal in enumerate(history[:10], 1):
                status = "✅" if signal.get('success') else "⏳" if signal.get('executed') else "📊"
                message += (
                    f"{i}. {status} <b>{signal['symbol']}</b>\n"
                    f"   Прибыль: ${signal.get('net_profit', 0):.2f}\n"
                    f"   Рейтинг: {signal.get('score', 0)}/100\n"
                    f"   Время: {signal['timestamp'][:16]}\n\n"
                )
                
            if len(history) > 10:
                message += f"... и еще {len(history) - 10} сигналов"
                
            await update.message.reply_text(message, parse_mode=ParseMode.HTML)
            
        except Exception as e:
            logger.error(f"Ошибка получения истории: {e}")
            await update.message.reply_text("❌ Ошибка получения истории")
            
    async def symbol_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Команда /symbol SYMBOL - история по символу"""
        if not context.args:
            await update.message.reply_text(
                "❌ Укажите символ\n"
                "Пример: /symbol DOGEUSDT"
            )
            return
            
        symbol = context.args[0].upper()
        
        if not self.history_manager:
            await update.message.reply_text("❌ Менеджер истории недоступен")
            return
            
        try:
            await update.message.reply_text(f"⏳ Загрузка данных для {symbol}...")
            
            symbol_stats = await self.history_manager.get_symbol_history(symbol, days=30)
            history = await self.history_manager.get_signal_history(symbol, days=7, limit=10)
            
            if symbol_stats.get('total_signals', 0) == 0:
                await update.message.reply_text(f"📊 Нет данных для {symbol}")
                return
                
            message = (
                f"📊 <b>История для {symbol}</b>\n\n"
                f"<b>Статистика за 30 дней:</b>\n"
                f"• Всего сигналов: <b>{symbol_stats['total_signals']}</b>\n"
                f"• Прибыльных: <b>{symbol_stats['profitable']}</b>\n"
                f"• Win Rate: <b>{symbol_stats['win_rate']:.1f}%</b>\n"
                f"• Общая прибыль: <b>${symbol_stats['total_profit']:.2f}</b>\n"
                f"• Средняя прибыль: <b>${symbol_stats['avg_profit']:.2f}</b>\n"
                f"• Лучший результат: <b>${symbol_stats['max_profit']:.2f}</b>\n\n"
                f"<b>Последние сигналы:</b>\n"
            )
            
            for signal in history[:5]:
                status = "✅" if signal.get('success') else "📊"
                message += (
                    f"{status} {signal['timestamp'][:16]} - "
                    f"${signal.get('net_profit', 0):.2f} "
                    f"(Score: {signal.get('score', 0)})\n"
                )
                
            await update.message.reply_text(message, parse_mode=ParseMode.HTML)
            
        except Exception as e:
            logger.error(f"Ошибка получения истории для {symbol}: {e}")
            await update.message.reply_text(f"❌ Ошибка получения истории для {symbol}")
            
    async def export_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Команда /export - экспорт истории"""
        if not self.history_manager:
            await update.message.reply_text("❌ Менеджер истории недоступен")
            return
            
        try:
            await update.message.reply_text("⏳ Экспорт данных...")
            
            filename = f"signals_history_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv"
            success = await self.history_manager.export_to_csv(filename, days=30)
            
            if success:
                with open(filename, 'rb') as f:
                    await update.message.reply_document(
                        document=f,
                        filename=filename,
                        caption="📊 Экспорт истории сигналов"
                    )
            else:
                await update.message.reply_text("❌ Ошибка экспорта данных")
                
        except Exception as e:
            logger.error(f"Ошибка экспорта: {e}")
            await update.message.reply_text("❌ Ошибка экспорта данных")
            
    async def status_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Команда /status - статус бота"""
        await self.scan_status_command(update, context)
        
    async def settings_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Команда /settings - настройки"""
        message = (
            f"⚙️ <b>Текущие настройки</b>\n\n"
            f"<b>Основные:</b>\n"
            f"• Интервал: {self.config.SCAN_INTERVAL} сек\n"
            f"• Окно поиска: {self.config.SEARCH_WINDOW} мин\n"
            f"• Капитал: ${self.config.CAPITAL:,.0f}\n"
            f"• Топ сигналов: {self.config.TOP_SIGNALS}\n\n"
            f"<b>Фильтры:</b>\n"
            f"• Min Funding: {self.config.MIN_FUNDING*100:.3f}%\n"
            f"• Min Profit: ${self.config.MIN_NET_PROFIT:.2f}\n"
            f"• Min Volume: {self.config.MIN_VOLUME:,.0f}\n"
            f"• Min OI: {self.config.MIN_OI:,.0f}\n"
            f"• Max Spread: {self.config.MAX_SPREAD*100:.2f}%\n"
            f"• Max Slippage: {self.config.MAX_SLIPPAGE*100:.2f}%\n\n"
            f"<b>Комиссии:</b>\n"
            f"• Spot Taker: {self.config.SPOT_TAKER_FEE*100:.2f}%\n"
            f"• Futures Taker: {self.config.FUTURES_TAKER_FEE*100:.2f}%\n\n"
            f"<b>Уведомления:</b>\n"
            f"• Времена: 30, 15, 10, 5, 2 мин, 30 сек"
        )
        
        await update.message.reply_text(message, parse_mode=ParseMode.HTML)
        
    async def help_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Команда /help - помощь"""
        message = (
            "ℹ️ <b>Помощь по боту</b>\n\n"
            "<b>Что делает бот:</b>\n"
            "Сканирует положительный funding rate на Bybit\n"
            "и отправляет сигналы для арбитража.\n\n"
            "<b>Команды управления:</b>\n"
            "/scan_start - Запустить сканирование\n"
            "/scan_stop - Остановить сканирование\n"
            "/scan_status - Статус сканирования\n"
            "/test_funding - Проверить funding rate\n\n"
            "<b>Команды статистики:</b>\n"
            "/stats - Статистика за 30 дней\n"
            "/top - Топ сигналов\n"
            "/history - История сигналов\n"
            "/symbol SYMBOL - История по символу\n"
            "/export - Экспорт истории в CSV\n\n"
            "<b>Другие команды:</b>\n"
            "/settings - Настройки\n"
            "/help - Эта справка\n\n"
            "<b>Уведомления:</b>\n"
            "Бот отправляет сигналы за:\n"
            "30, 15, 10, 5, 2 мин и 30 сек до funding"
        )
        
        await update.message.reply_text(message, parse_mode=ParseMode.HTML)
        
    async def button_callback(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Обработка нажатий на кнопки"""
        query = update.callback_query
        await query.answer()
        
        data = query.data
        
        if data == "scan_start":
            await self.scan_start_command(update, context)
        elif data == "scan_stop":
            await self.scan_stop_command(update, context)
        elif data == "scan_status":
            await self.scan_status_command(update, context)
        elif data == "test_funding":
            await self.test_funding_command(update, context)
        elif data == "stats":
            await self.stats_command(update, context)
        elif data == "top":
            await self.top_command(update, context)
        elif data == "history":
            await self.history_command(update, context)
        elif data == "export":
            await self.export_command(update, context)
        elif data == "settings":
            await self.settings_command(update, context)
        elif data == "help":
            await self.help_command(update, context)
        elif data.startswith("detail_"):
            symbol = data.replace("detail_", "")
            await query.message.reply_text(
                f"📊 Детали для {symbol}\n\n"
                "Функция в разработке..."
            )
        elif data.startswith("history_"):
            symbol = data.replace("history_", "")
            context.args = [symbol]
            await self.symbol_command(update, context)
            
    async def close(self):
        """Закрытие бота"""
        self.is_running = False
        if self.application:
            try:
                await self.application.updater.stop()
                await self.application.stop()
                await self.application.shutdown()
                logger.info("✅ Telegram бот закрыт")
            except Exception as e:
                logger.debug(f"Ошибка закрытия Telegram бота: {e}")