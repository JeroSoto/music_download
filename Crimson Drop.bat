@echo off
setlocal
cd /d "%~dp0"
title Crimson Drop

rem --- Primera vez: crea el entorno e instala el motor ---
if exist ".venv\Scripts\pythonw.exe" goto run

echo.
echo   Crimson Drop - preparando todo por primera vez (1-2 minutos)...
echo.
where py >nul 2>nul
if %errorlevel%==0 (
  py -3 -m venv .venv
) else (
  python -m venv .venv
)
if not exist ".venv\Scripts\python.exe" goto nopython

".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -q --upgrade pip
".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -q -r requirements.txt
if errorlevel 1 goto pipfail

where node >nul 2>nul
if errorlevel 1 (
  where deno >nul 2>nul
  if errorlevel 1 (
    echo.
    echo   AVISO: YouTube necesita Node.js o Deno para descargar.
    echo   Instala Node.js LTS desde https://nodejs.org y vuelve a abrir Crimson Drop.
    echo.
    pause
  )
)

:run
rem pythonw = sin ventana de consola; el servidor se apaga solo al cerrar la app
start "" ".venv\Scripts\pythonw.exe" -m crimson_drop --auto-exit
exit /b 0

:nopython
echo.
echo   No se encontro Python 3.10 o superior.
echo   Instalalo desde https://www.python.org/downloads/ (marca "Add python.exe to PATH")
echo   y vuelve a abrir este archivo.
echo.
pause
exit /b 1

:pipfail
echo.
echo   No se pudieron instalar las dependencias. Revisa tu conexion a internet
echo   y vuelve a intentarlo. Si persiste, borra la carpeta .venv y reintenta.
echo.
rmdir /s /q .venv >nul 2>nul
pause
exit /b 1
