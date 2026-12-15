@echo off
setlocal
cd /d "%~dp0"
where ollama >nul 2>nul || (echo Install Ollama for Windows and reopen this launcher. & pause & exit /b 1)
ollama show qwen2.5:1.5b >nul 2>nul || ollama pull qwen2.5:1.5b || (pause & exit /b 1)
if not exist ".venv\Scripts\python.exe" python -m venv .venv
if not exist ".venv\Scripts\python.exe" (echo Install Python 3.11 or 3.12 and enable PATH. & pause & exit /b 1)
.venv\Scripts\python.exe -c "import langgraph.graph" 2>nul || .venv\Scripts\python.exe -m pip install -r requirements.txt || (pause & exit /b 1)
set OLLAMA_MODEL=qwen2.5:1.5b
.venv\Scripts\python.exe -c "import reportlab,pptx,xlsxwriter,psutil" 2>nul || .venv\Scripts\python.exe -m pip install -r report-requirements.txt || (pause & exit /b 1)
.venv\Scripts\python.exe app.py
pause
