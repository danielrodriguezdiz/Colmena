@echo off
rem Abre Colmena en el navegador. La primera vez prepara el entorno de Python.
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
  echo Preparando Colmena por primera vez. Tarda un minuto...
  python -m venv .venv || goto :sin_python
  ".venv\Scripts\python.exe" -m pip install --quiet --upgrade pip
  ".venv\Scripts\python.exe" -m pip install --quiet -r requirements.txt || goto :fallo
)

start "Colmena" /min ".venv\Scripts\python.exe" -m colmena
exit /b 0

:sin_python
echo.
echo No encuentro Python. Instala Python 3.10 o superior desde python.org
echo (marca "Add python.exe to PATH") y vuelve a abrir Colmena.
pause
exit /b 1

:fallo
echo.
echo No se pudieron instalar las dependencias. Revisa tu conexion e intentalo de nuevo.
pause
exit /b 1
