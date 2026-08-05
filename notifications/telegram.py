# notifications/telegram.py
import asyncio
from typing import List, Dict, Any, Optional
from telegram import Bot, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.constants import ParseMode
from datetime import datetime, timedelta
from config import Config
from logger import setup_logger

logger = setup_logger(__name__)

class TelegramNotifier:
    """Отправка уведомлений в Telegram"""
    
    def __init__(self, config: Config = None):
        if config is None:
            config = Config.load()
        self.config = config
        self.bot = None
        self.chat_id = config.TELEGRAM_CHAT_ID
        self.token = config.TELEGRAM_BOT_TOKEN
        self._initialized = False
        
    async def initialize(self):
        """Инициализация бота"""
        if self._initialized:
            return True
            
        if not self.token:
            logger.warning("⚠️ Telegram токен не найден")
            return False
            
        try:
            self.bot = Bot(token=self.token)
            me = await self.bot.get_me()
            self._initialized = True
            logger.info(f"✅ Telegram бот инициализирован (@{me.username})")
            return True
        except Exception as e:
            logger.error(f"❌ Ошибка инициализации Telegram бота: {e}")
            return False
            
    async def send_signal(self, signal: Dict[str, Any]):
        """Отправка сигнала в Telegram"""
        if not self._initialized or not self.bot or not self.chat_id:
            return
            
        try:
            message = self._format_signal_message(signal)
            
            keyboard = [
                [
                    InlineKeyboardButton("📊 Подробнее", callback_data=f"detail_{signal['symbol']}"),
                    InlineKeyboardButton("📈 История", callback_data=f"history_{signal['symbol']}")
                ]
            ]
            reply_markup = InlineKeyboardMarkup(keyboard)
            
            await self.bot.send_message(
                chat_id=self.chat_id,
                text=message,
                parse_mode=ParseMode.HTML,
                reply_markup=reply_markup,
                disable_web_page_preview=True
            )
            
            logger.info(f"📤 Отправлен сигнал для {signal['symbol']} (Score: {signal['score']}/100)")
            
        except Exception as e:
            logger.error(f"Ошибка отправки сигнала в Telegram: {e}")
            
    async def send_alert(self, message: str, alert_type: str = "info"):
        """
        Отправка алерта/уведомления в Telegram
        
        Args:
            message: Текст сообщения
            alert_type: Тип алерта (info, warning, error, success)
        """
        if not self._initialized or not self.bot or not self.chat_id:
            logger.warning("⚠️ Бот не инициализирован, не могу отправить алерт")
            return
            
        emoji = {
            'info': 'ℹ️',
            'warning': '⚠️',
            'error': '❌',
            'success': '✅'
        }.get(alert_type, 'ℹ️')
        
        try:
            await self.bot.send_message(
                chat_id=self.chat_id,
                text=f"{emoji} {message}",
                parse_mode=ParseMode.HTML
            )
            logger.info(f"📤 Отправлен алерт: {alert_type} - {message[:50]}...")
        except Exception as e:
            logger.error(f"❌ Ошибка отправки алерта в Telegram: {e}")
            
    async def send_statistics(self, stats: Dict[str, Any]):
        """Отправка статистики"""
        if not self._initialized or not self.bot or not self.chat_id:
            return
            
        try:
            message = self._format_statistics_message(stats)
            await self.bot.send_message(
                chat_id=self.chat_id,
                text=message,
                parse_mode=ParseMode.HTML
            )
        except Exception as e:
            logger.error(f"Ошибка отправки статистики в Telegram: {e}")
            
    def _format_signal_message(self, signal: Dict[str, Any]) -> str:
        """Форматирование сообщения о сигнале"""
        
        if signal['score'] >= 80:
            emoji = "🟢"
        elif signal['score'] >= 60:
            emoji = "🟡"
        elif signal['score'] >= 40:
            emoji = "🟠"
        else:
            emoji = "🔴"
            
        time_until = signal.get('time_until', 0)
        minutes = int(time_until // 60)
        seconds = int(time_until % 60)
        time_str = f"{minutes} мин {seconds} сек"
        
        funding_percent = signal.get('funding_rate', 0) * 100
        fees = signal.get('fees_breakdown', {})
        spread_percent = signal.get('spread_percent', 0)
        oi_score = signal.get('oi_score', 0)
        
        funding_trend = signal.get('funding_trend', {})
        trend_emoji = "📈" if funding_trend.get('trend') == 'up' else "📉" if funding_trend.get('trend') == 'down' else "➡️"
        trend_desc = funding_trend.get('description', 'Нет данных')
        
        oi_emoji = "💪" if oi_score >= 80 else "👍" if oi_score >= 60 else "👌" if oi_score >= 40 else "😐"
        
        message = f"""
{emoji} <b>🚀 СИГНАЛ ПОЛОЖИТЕЛЬНОГО FUNDING</b>

<b>📈 {signal['symbol']}</b>

<b>💰 Funding Rate:</b>
+{funding_percent:.3f}%

<b>⏱ До начисления:</b>
{time_str}

<b>📊 Тренд Funding:</b>
{trend_emoji} {trend_desc}

<b>💵 Капитал:</b>
${signal.get('capital', 0):,.0f}

<b>📈 Ожидаемый Funding:</b>
${signal.get('gross_profit', 0):.2f}

<b>💳 Комиссии:</b>
${signal.get('total_fees', 0):.2f}
  • Spot Buy: ${fees.get('spot_buy', 0):.2f}
  • Futures Sell: ${fees.get('futures_sell', 0):.2f}
  • Spot Sell: ${fees.get('spot_sell', 0):.2f}
  • Futures Buy: ${fees.get('futures_buy', 0):.2f}

<b>✅ Чистая прибыль:</b>
${signal.get('net_profit', 0):.2f}

<b>📊 APR:</b>
{signal.get('apr', 0):.0f}%

<b>📊 Объем:</b>
{signal.get('volume', 0)/1_000_000:.1f} млн USDT

<b>📊 Open Interest:</b>
{signal.get('open_interest', 0)/1_000_000:.1f} млн USDT
{oi_emoji} OI Score: {oi_score}/100

<b>📊 Спред:</b>
{spread_percent:.2f}%

<b>⭐ Рейтинг:</b>
{signal['score']}/100 ({signal.get('grade', 'F')})

<b>💡 Рекомендация:</b>
{signal.get('recommendation', 'Вход через 8-9 минут')}
"""
        return message
        
    def _format_statistics_message(self, stats: Dict[str, Any]) -> str:
        """Форматирование сообщения со статистикой"""
        message = f"""
📊 <b>СТАТИСТИКА ЗА 30 ДНЕЙ</b>

━━━━━━━━━━━━━━━━━━━━

<b>📊 Общая статистика:</b>
• Найдено сигналов: <b>{stats.get('total_signals', 0)}</b>
• Прибыльных: <b>{stats.get('profitable', 0)}</b>
• Win Rate: <b>{stats.get('win_rate', 0):.1f}%</b>
• Уникальных монет: <b>{stats.get('unique_symbols', 0)}</b>

<b>💰 Финансовые показатели:</b>
• Общая прибыль: <b>${stats.get('total_profit', 0):.2f}</b>
• Средняя прибыль: <b>${stats.get('avg_profit', 0):.2f}</b>
• Лучший результат: <b>${stats.get('max_profit', 0):.2f}</b>
• Худший результат: <b>${stats.get('min_profit', 0):.2f}</b>

<b>📈 Успешные сделки:</b>
• Средняя прибыль: <b>${stats.get('avg_profit_success', 0):.2f}</b>
• Количество: <b>{stats.get('profitable', 0)}</b>
"""
        return message
        
    async def close(self):
        """Закрытие соединения"""
        if self.bot and self._initialized:
            try:
                await self.bot.close()
                self._initialized = False
                logger.info("✅ Telegram бот закрыт")
            except Exception as e:
                logger.debug(f"Ошибка закрытия Telegram бота: {e}")