@echo off
setlocal

set "SCRIPT_DIR=%~dp0"
set "MENU_DIR=%SCRIPT_DIR%ts"

set "PYTHON_CMD="
if defined LLM_TRANSLATOR_PYTHON (
    if exist "%LLM_TRANSLATOR_PYTHON%" set "PYTHON_CMD=%LLM_TRANSLATOR_PYTHON%"
)
if not defined PYTHON_CMD (
    python --version >nul 2>&1 && set "PYTHON_CMD=python"
)
if not defined PYTHON_CMD (
    py --version >nul 2>&1 && set "PYTHON_CMD=py"
)
if defined PYTHON_CMD (
    "%PYTHON_CMD%" "%SCRIPT_DIR%scripts\ensure_deps.py" --quiet
    if errorlevel 1 exit /b 1
)

if not exist "%MENU_DIR%\node_modules" (
    echo Installing TypeScript menu dependencies...
    pushd "%MENU_DIR%" >nul
    call npm install
    if errorlevel 1 (
        popd >nul
        echo Failed to install TypeScript menu dependencies.
        exit /b 1
    )
    popd >nul
)

pushd "%MENU_DIR%" >nul
call npm start
set "EXIT_CODE=%ERRORLEVEL%"
popd >nul

exit /b %EXIT_CODE%
