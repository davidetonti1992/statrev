@echo off
setlocal enabledelayedexpansion

:: ==============================
:: CREA STATREV BUILD (solo popup, senza console)
:: ==============================

cd /d "%~dp0"

set "DESKTOP=%USERPROFILE%\Desktop"
set "BUILD_DIR=%~dp0"
set "OUTPUT_DIR=%DESKTOP%\StatRev"
set "ICON_PATH=%~dp0magnifier.ico"
set "AUTH_PATH=%~dp0auth"

echo Creazione cartelle su %OUTPUT_DIR% ...
mkdir "%OUTPUT_DIR%" >nul 2>&1
mkdir "%OUTPUT_DIR%\download" >nul 2>&1
mkdir "%OUTPUT_DIR%\temp" >nul 2>&1

if not exist "main.py" (
    echo ❌ ERRORE: main.py mancante.
    pause
    exit /b
)

if exist "%ICON_PATH%" (
    echo ✅ Icona trovata.
    set ICON_FLAG=--icon="%ICON_PATH%" --add-data "%ICON_PATH%;."
) else (
    echo ⚠️ Nessuna icona trovata, continuazione senza icona.
    set ICON_FLAG=
)

if not exist "%AUTH_PATH%" (
    echo ⚠️ ATTENZIONE: Cartella "auth" mancante. La licenza potrebbe non funzionare.
) else (
    echo ✅ Cartella auth trovata, includo public.pem nel build.
)

echo 🔧 Creazione dell'eseguibile (solo GUI, nessuna console)...
pyinstaller --onefile --noconsole ^
%ICON_FLAG% ^
--add-data "%AUTH_PATH%;auth" ^
--distpath "%OUTPUT_DIR%" ^
--workpath "%TEMP%\build_statrev" ^
--specpath "%TEMP%\spec_statrev" ^
"main.py"

if %ERRORLEVEL% NEQ 0 (
    echo ❌ Errore durante la creazione dell'eseguibile.
    pause
    exit /b
)

echo 🧹 Pulizia file temporanei...
rmdir /s /q "%TEMP%\build_statrev" >nul 2>&1
rmdir /s /q "%TEMP%\spec_statrev" >nul 2>&1
rmdir /s /q "build" >nul 2>&1
del /q "main.spec" >nul 2>&1

echo.
echo ✅ Build completato con successo!
echo Il file statrev.exe e' stato creato in:
echo %OUTPUT_DIR%
echo.
echo Ora puoi aggiungere:
echo   - file.lic
echo   - lista_ispettori.csv
echo nella stessa cartella.
pause
