@echo off
setlocal
cd /d "%~dp0"
title WhatsApp Web Portable - Setup

echo WhatsApp Web Portable - Setup
echo =============================
where py >nul 2>nul
if errorlevel 1 goto nopython

py -3 "WhatsAppWeb.pyw" --setup
if errorlevel 1 goto fail

echo.
echo Fertig. Start ueber "WhatsApp Web Portable.lnk".
pause
exit /b 0

:nopython
echo.
echo Python 3 / py.exe wurde nicht gefunden.
echo Fuer die extern aktualisierbare Playwright-Runtime wird Python 3 benoetigt.
pause
exit /b 1

:fail
echo.
echo Setup fehlgeschlagen. Details: data\runtime.log
pause
exit /b 1
