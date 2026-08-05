@echo off
echo Останавливаем старые процессы...
taskkill /F /IM python.exe 2>nul
echo Запускаем бота...
cd /d "C:\Users\Alexandr\Desktop\Трейдинг\Fandingbot"
call venv\Scripts\activate
python main.py
pause