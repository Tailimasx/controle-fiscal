@echo off
rem Liga o sistema e abre o navegador. Para desligar: feche esta janela (ou Ctrl+C).
cd /d "%~dp0"
start "" /b cmd /c "ping -n 5 127.0.0.1 >nul & start http://127.0.0.1:8000"
.venv\Scripts\python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
pause
