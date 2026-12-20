@echo off
setlocal
cd /d "%~dp0" || exit /b 1
where python >nul 2>nul || (
    echo Activate a Python environment 1>&2
    exit /b 1
)
python . release %*
exit /b %errorlevel%
