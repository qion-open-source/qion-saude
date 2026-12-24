@echo off
title QiON — Desenvolvimento
cd /d "%~dp0"
echo.
echo  QiON — Servidor de desenvolvimento
echo  http://127.0.0.1:8000
echo.
start "" http://127.0.0.1:8000
.venv\Scripts\uvicorn app.main:app --reload
pause
