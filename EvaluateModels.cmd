@echo off
setlocal
cd /d "%~dp0"
set "PYTHON=python"
if exist ".venv\Scripts\python.exe" set "PYTHON=.venv\Scripts\python.exe"
"%PYTHON%" evaluate.py offline || goto failed
where ollama >nul 2>nul || goto missing
ollama show qwen2.5:1.5b >nul 2>nul || goto missing
ollama show qwen2.5:7b >nul 2>nul || goto missing
"%PYTHON%" evaluate.py qwen2.5:1.5b || goto failed
"%PYTHON%" evaluate.py qwen2.5:7b || goto failed
echo Finished. Refresh Model evaluation in the dashboard.
pause
exit /b 0
:missing
echo The rules benchmark is ready. Install both local Qwen models and start Ollama to compare them.
pause
exit /b 1
:failed
echo Could not complete the benchmark. Check the messages above.
pause
exit /b 1
