@echo off
echo Starting TorrentToZip Application...
echo.

REM Check if Python is installed
python --version >nul 2>&1
if errorlevel 1 (
    echo ERROR: Python is not installed or not in PATH
    echo Please install Python 3.8+ from https://python.org
    pause
    exit /b 1
)

REM Check if virtual environment exists
if not exist "venv\" (
    echo Creating virtual environment...
    python -m venv venv
    if errorlevel 1 (
        echo ERROR: Failed to create virtual environment
        pause
        exit /b 1
    )
)

REM Activate virtual environment
echo Activating virtual environment...
call venv\Scripts\activate.bat

REM Install dependencies
if not exist "venv\installed.marker" (
    echo Installing dependencies...
    pip install -r requirements.txt
    if errorlevel 1 (
        echo ERROR: Failed to install dependencies
        pause
        exit /b 1
    )
    echo. > venv\installed.marker
)

REM Create necessary directories
if not exist "uploads\" mkdir uploads
if not exist "downloads\" mkdir downloads
if not exist "zips\" mkdir zips

REM Start the application
echo.
echo ========================================
echo TorrentToZip Server Starting...
echo ========================================
echo Web Interface: http://localhost:5000
echo Press Ctrl+C to stop the server
echo ========================================
echo.

python main.py

pause