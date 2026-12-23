@echo off
rem Windows: doble clic. La primera vez instala lo que falta y tarda unos minutos.
cd /d "%~dp0"
if exist .venv\Scripts\python.exe goto mirar
where py >nul 2>&1 && py -3 -m venv .venv
if not exist .venv\Scripts\python.exe python -m venv .venv
if not exist .venv\Scripts\python.exe goto sinpython
:mirar
fc requirements.txt .venv\instalado.txt >nul 2>&1 && goto grafica
echo Instalando lo que falta. Solo pasa la primera vez...
.venv\Scripts\python -m pip install --disable-pip-version-check -r requirements.txt || goto mal
copy /y requirements.txt .venv\instalado.txt >nul
:grafica
if exist .venv\nvidia.txt goto abrir
where nvidia-smi >nul 2>&1 || goto abrir
echo Tienes una grafica NVIDIA: bajo lo necesario para usarla, algo mas de 1 GB...
.venv\Scripts\python -m pip install --disable-pip-version-check -r requisitos-nvidia.txt && copy /y requisitos-nvidia.txt .venv\nvidia.txt >nul
:abrir
rem Todo en una linea: al actualizarse cambia este mismo archivo y no hay que volver a leerlo
.venv\Scripts\python app.py %* & if errorlevel 1 (pause & exit /b 1) else (exit /b 0)
:sinpython
echo Falta Python. Bajalo de https://www.python.org/downloads/ y marca "Add python.exe to PATH".
pause
exit /b 1
:mal
if exist .venv\instalado.txt goto grafica
echo No he podido instalarlo. Mira la conexion y vuelve a abrirme.
pause
exit /b 1
