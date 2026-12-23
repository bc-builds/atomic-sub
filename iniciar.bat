@echo off
rem Windows: doble clic. La primera vez baja lo que falta (su propio Python incluido) y tarda unos minutos.
cd /d "%~dp0"
set PYTHONNOUSERSITE=1
set PY=.python\tools\python.exe
if exist .python\listo.txt goto mirar
echo Preparando Python. Solo pasa la primera vez...
if not exist .python mkdir .python
"%SystemRoot%\System32\curl.exe" -fsSL --retry 3 -o .python\python.zip https://www.nuget.org/api/v2/package/python/3.13.17 || goto mal
"%SystemRoot%\System32\tar.exe" -xf .python\python.zip -C .python || goto mal
%PY% -m ensurepip --upgrade >nul || goto mal
del .python\python.zip
echo 3.13.17> .python\listo.txt
:mirar
fc requirements.txt .python\instalado.txt >nul 2>&1 && goto grafica
echo Instalando lo que falta. Solo pasa la primera vez...
%PY% -m pip install --disable-pip-version-check --no-warn-script-location -r requirements.txt || goto mal
copy /y requirements.txt .python\instalado.txt >nul
:grafica
if exist .python\nvidia.txt goto abrir
where nvidia-smi >nul 2>&1 || goto abrir
echo Tienes una grafica NVIDIA: bajo lo necesario para usarla, algo mas de 1 GB...
%PY% -m pip install --disable-pip-version-check --no-warn-script-location -r requisitos-nvidia.txt && copy /y requisitos-nvidia.txt .python\nvidia.txt >nul
:abrir
rem Todo en una linea: al actualizarse cambia este mismo archivo y no hay que volver a leerlo
%PY% app.py %* & if errorlevel 1 (pause & exit /b 1) else (exit /b 0)
:mal
if exist .python\instalado.txt goto grafica
echo No he podido instalarlo. Mira la conexion y vuelve a abrirme.
pause
exit /b 1
