@echo off
cd /d "%~dp0"

rem O start.py carrega o .env (python-dotenv); o .bat nao le o arquivo.
.venv\Scripts\python.exe start.py %*
if %ERRORLEVEL% neq 0 (
    echo.
    echo Pressione qualquer tecla para fechar...
    pause > nul
)
