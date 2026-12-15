@echo off
setlocal
cd /d "%~dp0"
set OLLAMA_MODEL=
if not exist ".venv\Scripts\python.exe" python -m venv .venv
.venv\Scripts\python.exe -c "import reportlab,pptx,xlsxwriter,psutil" 2>nul || .venv\Scripts\python.exe -m pip install -r report-requirements.txt || (pause & exit /b 1)
.venv\Scripts\python.exe app.py
pause
