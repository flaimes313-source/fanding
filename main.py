# main.py
import asyncio
import sys
import signal
from pathlib import Path

# Добавляем корневую директорию в путь
sys.path.append(str(Path(__file__).parent))

from logger import setup_logger
from config import Config
from database import Database
from notifications.telegram import TelegramNotifier
from telegram_bot import TelegramBot
from scheduler import Scheduler
from storage.history import HistoryManager
from storage.positions import PositionManager

# Настройка логгера
logger = setup_logger(__name__)

class FundingBot:
    """Главный класс бота"""
    
    def __init__(self):
        self.db = None
        self.history_manager = None
        self.position_manager = None
        self.telegram_notifier = None
        self.telegram_bot = None
        self.scheduler = None
        self.is_running = False
        self.config = Config.load()
        
    async def initialize(self):
        """Инициализация всех компонентов"""
        logger.info("=" * 50)
        logger.info("🚀 Запуск Funding Bot для Bybit")
        logger.info("=" * 50)
        logger.info("ℹ️  Бот НЕ торгует, только анализирует")
        logger.info("ℹ️  Анализирует ТОЛЬКО положительный funding")
        logger.info("=" * 50)
        
        try:
            # 1. База данных
            logger.info("📂 Инициализация базы данных...")
            self.db = Database(self.config.DB_PATH)
            await self.db.initialize()
            logger.info("✅ База данных инициализирована")
            
            # 2. Менеджеры истории
            logger.info("📊 Инициализация менеджеров истории...")
            self.history_manager = HistoryManager(self.db)
            self.position_manager = PositionManager(self.db)
            logger.info("✅ Менеджеры истории и позиций инициализированы")
            
            # 3. Telegram уведомления
            logger.info("📱 Инициализация Telegram уведомлений...")
            self.telegram_notifier = TelegramNotifier(self.config)
            await self.telegram_notifier.initialize()
            logger.info("✅ Telegram уведомления инициализированы")
            
            # 4. Telegram бот для команд
            logger.info("🤖 Инициализация Telegram бота...")
            self.telegram_bot = TelegramBot()
            self.telegram_bot.db = self.db
            self.telegram_bot.history_manager = self.history_manager
            self.telegram_bot.position_manager = self.position_manager
            
            # Передаем notifier в бота
            self.telegram_bot.notifier = self.telegram_notifier
            
            await self.telegram_bot.initialize_bot_only()
            logger.info("✅ Telegram бот инициализирован")
            
            # 5. Планировщик
            logger.info("⏰ Инициализация планировщика...")
            self.scheduler = Scheduler(self.db, self.telegram_notifier)
            self.scheduler.history_manager = self.history_manager
            self.scheduler.position_manager = self.position_manager
            
            # Передаем планировщик в бота
            self.telegram_bot.scheduler = self.scheduler
            
            self.is_running = True
            logger.info("=" * 50)
            logger.info("✅ ВСЕ КОМПОНЕНТЫ ИНИЦИАЛИЗИРОВАНЫ")
            logger.info("=" * 50)
            
            # Отправляем приветственное сообщение
            try:
                await self.telegram_notifier.send_alert(
                    "🚀 <b>БОТ ЗАПУЩЕН</b>\n\n"
                    "Бот готов к сканированию.\n"
                    "Для запуска сканирования используйте команду /scan_start\n"
                    "Для просмотра всех команд используйте /help",
                    "success"
                )
            except Exception as e:
                logger.warning(f"⚠️ Не удалось отправить приветственное сообщение: {e}")
            
            return True
            
        except Exception as e:
            logger.error(f"❌ Ошибка инициализации: {e}")
            import traceback
            traceback.print_exc()
            return False
        
    async def start(self):
        """Запуск бота"""
        if not self.is_running:
            logger.error("❌ Бот не инициализирован")
            return
            
        try:
            # Настройка обработки сигналов
            loop = asyncio.get_event_loop()
            for sig in (signal.SIGINT, signal.SIGTERM):
                try:
                    loop.add_signal_handler(
                        sig,
                        lambda: asyncio.create_task(self.shutdown())
                    )
                    logger.info(f"✅ Обработчик сигнала {sig.name} установлен")
                except RuntimeError as e:
                    logger.warning(f"⚠️ Не удалось установить обработчик сигнала {sig.name}: {e}")
            
            # Запускаем Telegram бот (поллинг)
            logger.info("📡 Запуск Telegram бота (поллинг)...")
            await self.telegram_bot.start_polling()
            
            logger.info("=" * 50)
            logger.info("✅ БОТ УСПЕШНО ЗАПУЩЕН!")
            logger.info("📱 Используйте команды в Telegram для управления")
            logger.info("=" * 50)
            
            # Держим бота активным
            while self.is_running:
                await asyncio.sleep(1)
            
        except KeyboardInterrupt:
            logger.info("👋 Остановка по запросу пользователя")
        except Exception as e:
            logger.error(f"❌ Критическая ошибка при запуске: {e}")
            import traceback
            traceback.print_exc()
        finally:
            await self.shutdown()
            
    async def shutdown(self):
        """Graceful shutdown"""
        if not self.is_running:
            return
            
        logger.info("🛑 Выполняется остановка...")
        self.is_running = False
        
        # Останавливаем планировщик
        if self.scheduler:
            try:
                if self.scheduler.is_running:
                    await self.scheduler.stop()
                logger.info("✅ Планировщик остановлен")
            except Exception as e:
                logger.error(f"❌ Ошибка остановки планировщика: {e}")
            
        # Закрываем Telegram бот
        if self.telegram_bot:
            try:
                await self.telegram_bot.close()
                logger.info("✅ Telegram бот закрыт")
            except Exception as e:
                logger.error(f"❌ Ошибка закрытия Telegram бота: {e}")
            
        # Закрываем базу данных
        if self.db:
            try:
                await self.db.close()
                logger.info("✅ База данных закрыта")
            except Exception as e:
                logger.error(f"❌ Ошибка закрытия БД: {e}")
            
        logger.info("✅ Бот полностью остановлен")

async def main():
    """Главная функция"""
    logger.info("=" * 50)
    logger.info("📊 Funding Bot v2.0")
    logger.info("=" * 50)
    
    bot = FundingBot()
    
    try:
        # Инициализация
        if not await bot.initialize():
            logger.error("❌ Ошибка инициализации бота")
            return
            
        # Запуск
        await bot.start()
        
    except KeyboardInterrupt:
        logger.info("👋 Программа прервана пользователем")
    except Exception as e:
        logger.error(f"❌ Неожиданная ошибка: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)

if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        logger.info("👋 Программа прервана")
    except Exception as e:
        logger.error(f"❌ Критическая ошибка: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)