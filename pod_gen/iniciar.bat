@echo off
cd /d "%~dp0"
if not exist .venv (
  py -3.12 -m venv .venv || goto error
  .venv\Scripts\python -m pip install -r requirements.txt || goto error
)
start "" /b cmd /c "timeout /t 4 >nul && start http://127.0.0.1:8010"
.venv\Scripts\python -m uvicorn --factory podgen.api:app_local --host 127.0.0.1 --port 8010
goto :eof
:error
echo No se pudo preparar el entorno.
pause
