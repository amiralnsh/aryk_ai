@echo off
cd /d D:\aryk_ai_bot
echo Запуск виртуального окружения...
call .venv\Scripts\activate.bat

echo Убедитесь, что все зависимости установлены.
echo (Если бот запускается впервые, выполните: pip install -r requirements.txt)
echo.

echo Запуск Telegram-бота...
python main.py

echo.
echo Бот остановлен. Нажмите любую клавишу для выхода.
pause >nul
