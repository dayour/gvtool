@echo off
REM ============================================================
REM  Guidance Video Tools - launcher
REM  Sets up a local venv, installs deps, and starts the hub.
REM ============================================================
setlocal EnableDelayedExpansion

cd /d "%~dp0"

set "VENV_DIR=.venv315"
set "VENV_PY=%VENV_DIR%\Scripts\python.exe"
set "BASE_PY=python"
set "BASE_PY_ARGS="
set "PORT=%~1"
if "%PORT%"=="" set "PORT=8501"

echo.
echo === Guidance Video Tools launcher ===
echo Working dir: %CD%
echo Target port: %PORT%
echo.

REM --- locate a base python ---
where py >nul 2>&1
if not errorlevel 1 (
    py -3.15 -c "import sys; sys.exit(sys.version_info < (3, 15))" >nul 2>&1
    if not errorlevel 1 (
        set "BASE_PY=py"
        set "BASE_PY_ARGS=-3.15"
    )
)
%BASE_PY% %BASE_PY_ARGS% -c "import sys; sys.exit(sys.version_info < (3, 15))" >nul 2>&1
if errorlevel 1 (
    echo [ERROR] Python 3.15 or newer is required for the media dependencies.
    exit /b 1
)

REM --- create venv if missing ---
if not exist "%VENV_PY%" (
    echo [setup] Creating virtual environment in %VENV_DIR% ...
    %BASE_PY% %BASE_PY_ARGS% -m venv "%VENV_DIR%"
    if errorlevel 1 (
        echo [ERROR] Failed to create virtual environment.
        exit /b 1
    )
) else (
    echo [setup] Reusing existing virtual environment.
)

"%VENV_PY%" -c "import sys; sys.exit(sys.version_info < (3, 15))"
if errorlevel 1 (
    echo [ERROR] %VENV_DIR% must use Python 3.15 or newer. Existing environments were preserved.
    exit /b 1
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
