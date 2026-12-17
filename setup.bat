@echo off
rem One-time setup for Scrapforged: venv, dependencies and .env file.
cd /d "%~dp0"

echo [1/3] Creating the Python 3.11 virtual environment...
if exist ".venv\Scripts\python.exe" (
    echo       .venv already exists, skipping.
) else (
    py -3.11 -m venv .venv
    if errorlevel 1 (
        echo.
        echo ERROR: Could not create the venv with Python 3.11.
        echo Install Python 3.11 from https://www.python.org/downloads/ and run this again.
        pause
        exit /b 1
    )
)

echo [2/3] Installing dependencies...
".venv\Scripts\python.exe" -m pip install --upgrade pip --quiet
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 (
    echo.
    echo ERROR: Installing dependencies failed. Check your internet connection and try again.
    pause
    exit /b 1
)

echo [3/3] Preparing the .env file...
if exist ".env" (
    echo       .env already exists, leaving it untouched.
) else (
    copy ".env.example" ".env" >nul
    echo       Created .env. Open it and paste your Gemini API key.
)

echo.
echo Setup complete. Start the game with run.bat
pause
