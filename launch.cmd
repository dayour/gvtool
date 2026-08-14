@echo off
REM ============================================================
REM  Guidance Video Tools - launcher
REM  Sets up a local venv, installs deps, and starts the hub.
REM ============================================================
setlocal EnableDelayedExpansion

cd /d "%~dp0"

set "VENV_DIR=.venv"
set "VENV_PY=%VENV_DIR%\Scripts\python.exe"
set "PORT=%~1"
if "%PORT%"=="" set "PORT=8501"

echo.
echo === Guidance Video Tools launcher ===
echo Working dir: %CD%
echo Target port: %PORT%
echo.

REM --- locate a base python ---
where python >nul 2>&1
if errorlevel 1 (
    echo [ERROR] Python was not found on PATH. Install Python 3.x and retry.
    exit /b 1
)

REM --- create venv if missing ---
if not exist "%VENV_PY%" (
    echo [setup] Creating virtual environment in %VENV_DIR% ...
    python -m venv "%VENV_DIR%"
    if errorlevel 1 (
        echo [ERROR] Failed to create virtual environment.
        exit /b 1
    )
) else (
    echo [setup] Reusing existing virtual environment.
)

REM --- upgrade pip tooling ---
echo [setup] Upgrading pip / setuptools / wheel ...
"%VENV_PY%" -m pip install --upgrade pip setuptools wheel
if errorlevel 1 (
    echo [ERROR] Failed to upgrade pip tooling.
    exit /b 1
)

REM --- install requirements ---
echo [setup] Installing Python requirements ...
"%VENV_PY%" -m pip install -r requirements.txt
if errorlevel 1 (
    echo [ERROR] Failed to install requirements.
    exit /b 1
)

REM --- install playwright browser (best effort) ---
echo [setup] Installing Playwright Chromium (best effort) ...
"%VENV_PY%" -m playwright install chromium

REM --- launch the hub ---
echo.
echo [run] Starting Streamlit hub on http://localhost:%PORT% ...
echo [run] Press Ctrl+C to stop.
echo.
"%VENV_PY%" -m streamlit run app.py --server.port %PORT%

endlocal
