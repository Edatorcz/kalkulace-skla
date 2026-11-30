@echo off
rem Spusteni kalkulacky. Pri prvnim spusteni se vytvori prostredi .venv a doinstaluji knihovny.
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo Vytvarim prostredi Pythonu...
    py -3 -m venv .venv 2>nul || python -m venv .venv
    if not exist ".venv\Scripts\python.exe" goto :nopython
)

".venv\Scripts\python.exe" -c "import PySide6.QtWidgets, reportlab" 2>nul
if errorlevel 1 (
    echo Instaluji knihovny - jen poprve, muze to trvat par minut...
    if exist "wheels\" (
        ".venv\Scripts\python.exe" -m pip install --disable-pip-version-check --no-index --find-links wheels -r requirements.txt
    ) else (
        ".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -r requirements.txt
    )
    if errorlevel 1 goto :installfail
)

start "" ".venv\Scripts\pythonw.exe" run.py
exit /b 0

:nopython
echo.
echo Nepodarilo se najit Python. Nainstalujte Python 3.10 nebo novejsi z python.org.
pause
exit /b 1

:installfail
echo.
echo Instalace knihoven selhala - zkontrolujte pripojeni k internetu a zkuste to znovu.
pause
exit /b 1
