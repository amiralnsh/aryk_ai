@echo off
cd /d D:\aryk_ai\aryk_ai_bot
echo Starting ARYK.AI API...
call venv\Scripts\activate.bat
python -m uvicorn api:app --reload --host 0.0.0.0 --port 8000
pause
