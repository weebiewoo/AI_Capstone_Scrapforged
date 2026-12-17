@echo off
rem Launch Scrapforged in the browser (run setup.bat once first).
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo The virtual environment is missing. Run setup.bat first.
    pause
    exit /b 1
)

".venv\Scripts\python.exe" -m streamlit run app.py
pause
