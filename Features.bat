@echo off
setlocal
cd /d "%~dp0"
title WhatsApp Web Portable - Features

if not exist ".venv\Scripts\python.exe" (
  echo Lokale Runtime fehlt - Setup wird ausgefuehrt.
  call Setup.bat
  if not exist ".venv\Scripts\python.exe" exit /b 1
)

:menu
cls
echo =====================================================
echo   WhatsApp Web Portable - Features
echo =====================================================
echo   1  WhatsApp starten
echo   2  Playwright + Chromium aktualisieren
echo   3  Haengende Prozesse / Profil-Lock reparieren
echo   4  Shortcut neu erstellen / Taskleisten-ID setzen
echo   5  Theme: Dark
echo   6  Theme: Light
echo   7  Theme: System
echo   8  Mikrofon AN  ^(Voice + Audioanruf^)
echo   9  Mikrofon AUS
echo  10  WhatsApp-Profil/Login LOESCHEN
echo  11  Portable EXE bauen ^(App+Setup+Icon integriert^)
echo   0  Beenden
echo =====================================================
set /p choice=Auswahl: 

if "%choice%"=="1" goto startapp
if "%choice%"=="2" goto updateruntime
if "%choice%"=="3" goto repair
if "%choice%"=="4" goto shortcut
if "%choice%"=="5" goto dark
if "%choice%"=="6" goto light
if "%choice%"=="7" goto systemtheme
if "%choice%"=="8" goto micon
if "%choice%"=="9" goto micoff
if "%choice%"=="10" goto reset
if "%choice%"=="11" goto buildexe
if "%choice%"=="0" exit /b 0
goto menu

:startapp
rem Features startet immer den aktuellen Quellstand. Eine eventuell alte EXE
rem darf eine frisch aktualisierte WhatsAppWeb.pyw nicht verdeckt ueberstimmen.
start "" ".venv\Scripts\pythonw.exe" "WhatsAppWeb.pyw"
goto menu

:updateruntime
".venv\Scripts\python.exe" "WhatsAppWeb.pyw" --update-runtime
goto pausemenu

:repair
".venv\Scripts\python.exe" "WhatsAppWeb.pyw" --repair
goto pausemenu

:shortcut
".venv\Scripts\python.exe" "WhatsAppWeb.pyw" --create-shortcut
goto pausemenu

:dark
".venv\Scripts\python.exe" "WhatsAppWeb.pyw" --set-theme dark
goto pausemenu

:light
".venv\Scripts\python.exe" "WhatsAppWeb.pyw" --set-theme light
goto pausemenu

:systemtheme
".venv\Scripts\python.exe" "WhatsAppWeb.pyw" --set-theme system
goto pausemenu

:micon
".venv\Scripts\python.exe" "WhatsAppWeb.pyw" --set-microphone on
goto pausemenu

:micoff
".venv\Scripts\python.exe" "WhatsAppWeb.pyw" --set-microphone off
goto pausemenu

:buildexe
".venv\Scripts\python.exe" "WhatsAppWeb.pyw" --build-launcher-exe
goto pausemenu

:reset
set /p sure=Profil/Login wirklich loeschen? [J/N]: 
if /i "%sure%"=="J" ".venv\Scripts\python.exe" "WhatsAppWeb.pyw" --reset-profile
goto pausemenu

:pausemenu
echo.
pause
goto menu
