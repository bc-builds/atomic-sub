# Instala con la interfaz de verdad, subtitula, se actualiza sola y se desinstala. Deja capturas en capturas\
param([string]$Instalador)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Windows.Forms, System.Drawing, UIAutomationClient, UIAutomationTypes
Add-Type 'using System;using System.Runtime.InteropServices;public class V{[DllImport("user32.dll")]public static extern bool SetForegroundWindow(IntPtr h);[DllImport("user32.dll")]public static extern void keybd_event(byte k,byte s,uint f,UIntPtr e);}'
New-Item -ItemType Directory -Force capturas | Out-Null
function Captura($n) {
  $r = [Windows.Forms.Screen]::PrimaryScreen.Bounds
  $b = New-Object Drawing.Bitmap $r.Width, $r.Height
  [Drawing.Graphics]::FromImage($b).CopyFromScreen(0, 0, 0, 0, $b.Size)
  $b.Save("$pwd\capturas\$n.png")
}
function ConWindows([byte]$k) { foreach ($t in @(0x5B, 0), @($k, 0), @($k, 2), @(0x5B, 2)) { [V]::keybd_event($t[0], 0, $t[1], [UIntPtr]::Zero) } }
# lo que hay en pantalla con ese nombre, sea del programa que sea
function EnPantalla($patron) {
  $todo = [Windows.Automation.Condition]::TrueCondition
  foreach ($v in [Windows.Automation.AutomationElement]::RootElement.FindAll('Children', $todo)) {
    if ($v.Current.ClassName -notin 'Shell_TrayWnd', 'TopLevelWindowForOverflowXamlIsland', 'NotifyIconOverflowWindow', 'Windows.UI.Core.CoreWindow', 'WindowsForms10.Window') { if ($v.Current.ClassName -notlike 'WindowsForms10*') { continue } }
    foreach ($e in $v.FindAll('Subtree', $todo)) { if ($e.Current.Name -match $patron) { return $e } }
  }
}
function Esperar($que, $s, [scriptblock]$c) {
  for ($i = 0; $i -lt $s * 2; $i++) { if (& $c) { Write-Host "ok: $que ($($i / 2) s)"; return }; Start-Sleep -Milliseconds 500 }
  Captura "fallo"; throw "No ha pasado: $que"
}
$url = 'http://127.0.0.1:8775'
function Estado { try { Invoke-RestMethod "$url/api/estado" -TimeoutSec 3 } catch { $null } }
function Lista { Invoke-RestMethod "$url/api/trabajos" }
function Ultimo { (Lista)[-1] }
function Subir($f) { Invoke-RestMethod "$url/api/subir?nombre=$(Split-Path $f -Leaf)" -Method Post -Headers @{ 'X-Atomic' = 'sub' } -ContentType application/octet-stream -InFile $f }
function Api($ruta, $datos) { Invoke-RestMethod "$url/api/$ruta" -Method Post -Headers @{ 'X-Atomic' = 'sub' } -ContentType application/json -Body ($datos | ConvertTo-Json -Depth 5) }
function Proceso { Get-Process 'Atomic Sub' -ErrorAction SilentlyContinue | Where-Object { $_.Path -like "$app\*" } }
function Ventana { Proceso | Where-Object { $_.MainWindowTitle -eq 'Atomic Sub' } | Select-Object -First 1 }
function Asistente { Get-Process | Where-Object { $_.MainWindowTitle -like '*Atomic Sub*' -and $_.ProcessName -like 'Atomic-Sub-Instalador*' } | Select-Object -First 1 }
function Intro { [V]::SetForegroundWindow((Asistente).MainWindowHandle) | Out-Null; Start-Sleep -Milliseconds 400; [Windows.Forms.SendKeys]::SendWait('{ENTER}') }

$app = "$env:LOCALAPPDATA\Programs\Atomic Sub"
$datos = "$env:LOCALAPPDATA\Atomic Sub"
$menu = "$([Environment]::GetFolderPath('Programs'))\Atomic Sub.lnk"
$escritorio = "$([Environment]::GetFolderPath('Desktop'))\Atomic Sub.lnk"

# una version 99 de mentira: este mismo instalador
$falsa = New-Item -ItemType Directory -Force "$env:TEMP\falsa"
Copy-Item $Instalador "$falsa\nuevo.exe"
$suma = (Get-FileHash $Instalador -Algorithm SHA256).Hash.ToLower()
$json = ConvertTo-Json -Depth 5 @{ tag_name = 'v99.0.1'; assets = @(@{ name = 'nuevo.exe'; digest = "sha256:$suma"; browser_download_url = 'http://127.0.0.1:9124/nuevo.exe' }) }
[IO.File]::WriteAllText("$falsa\lista.json", $json)
$web = Start-Process python "-m http.server 9124 --bind 127.0.0.1 --directory `"$falsa`"" -PassThru -WindowStyle Hidden
$env:ATOMIC_SUB_VERSIONES = 'http://127.0.0.1:9124/lista.json'
$env:ATOMIC_SUB_QUIETO = '6'
$env:ATOMIC_SUB_OCIO = '8'

function Quieto { -not (Get-Process instalador*, 'Atomic-Sub-Instalador*' -ErrorAction SilentlyContinue) }
function Fecha { (Get-Item "$app\python" -ErrorAction SilentlyContinue).CreationTime }
function Abrir { Start-Process "$app\python\Atomic Sub.exe" "-I `"$app\escritorio.py`"" -WorkingDirectory $app; Esperar 'se abre' 90 { (Ventana) -and (Estado) } }

# --- quien tiene la primera version con clic derecho, ya publicada, llega solo a esta
$esta = (Get-Item $Instalador).BaseName -replace '.*-'
Invoke-WebRequest https://github.com/bc-builds/atomic-sub/releases/download/v0.2.7/Atomic-Sub-Instalador-0.2.7.exe -OutFile vieja.exe -MaximumRetryCount 8 -RetryIntervalSec 20
Start-Process .\vieja.exe '/VERYSILENT /SUPPRESSMSGBOXES /NORESTART' -Wait
Abrir
if ((Estado).version -ne '0.2.7') { throw 'No es la vieja' }
Set-Content "$datos\mio.txt" 'mis cosas'
Esperar 'la 0.2.7 baja esta' 90 { (Invoke-RestMethod "$url/api/novedad").version -eq '99.0.1' }
Remove-Item $escritorio
(Ventana).CloseMainWindow() | Out-Null
Esperar 'y al cerrarla se pone' 180 { (Test-Path "$app\version.txt") -and (Get-Content "$app\version.txt") -eq $esta -and (Quieto) }
if (Proceso) { throw 'Se ha vuelto a abrir' }
if (Test-Path $escritorio) { throw 'Ha vuelto a poner el icono' }
if ((Get-Content "$datos\mio.txt") -ne 'mis cosas') { throw 'Ha perdido los datos' }
Abrir
Esperar 'ensena las novedades' 30 { Test-Path "$datos\novedades.txt" }
Start-Sleep 2; Captura '9-novedades'
Proceso | Stop-Process -Force
Abrir
if ((Estado).novedades) { throw 'Las novedades salen dos veces' }
Write-Host 'ok: las novedades salen una sola vez'
Start-Process "$app\unins000.exe" '/VERYSILENT /SUPPRESSMSGBOXES' -Wait
Esperar 'fuera la vieja' 60 { -not (Test-Path "$app\python") -and -not (Test-Path $datos) -and -not (Test-Path $menu) }
Start-Sleep 3

Start-Process $Instalador
Esperar 'se abre el instalador' 60 { Asistente }
Start-Sleep 2; Captura '1-inicio'
Intro
Start-Sleep 5; Captura '2-instalando'
Esperar 'termina de instalar' 240 { Test-Path $menu }
Start-Sleep 5; Captura '3-listo'
if (-not (Test-Path $escritorio)) { throw 'Falta el icono del escritorio' }
if (-not (Get-StartApps | Where-Object { $_.AppID -eq 'AtomicSub.App' })) { throw 'Windows no la reconoce como app' }
Intro
try {
  Esperar 'la app responde' 90 { Estado }
  Esperar 'abre su propia ventana' 30 { Ventana }
  Start-Sleep 4; Captura '4-app'
  $mia = (Estado).version
  if ($mia -ne $esta) { throw "Dice que es la $mia" }
  if ((Invoke-WebRequest "$url/").Content -notmatch 'id="version"') { throw 'No ensena la version' }
  if ((Estado).novedades) { throw 'Recien instalada no tiene que ensenar novedades' }

  $flac = "$env:TEMP\jfk.flac"
  Invoke-WebRequest https://raw.githubusercontent.com/SYSTRAN/faster-whisper/master/tests/data/jfk.flac -OutFile $flac -MaximumRetryCount 8 -RetryIntervalSec 20
  $a = Invoke-RestMethod "$url/api/subir?nombre=jfk.flac" -Method Post -Headers @{ 'X-Atomic' = 'sub' } -ContentType application/octet-stream -InFile $flac
  Api trabajos @{ archivo = $a.id; pista = 0; idiomas = @('es'); calidad = 'rapida'; limpia = 'si'; nombres = 'Americanoz, Kennedy' } | Out-Null
  Esperar 'subtitula' 900 { @(Invoke-RestMethod "$url/api/trabajos")[0].estado -notin 'cola', 'marcha' }
  $t = @(Invoke-RestMethod "$url/api/trabajos")[0]
  if ($t.estado -ne 'listo') { throw "Trabajo: $($t.error)" }
  $srt = Get-Content "$env:USERPROFILE\Downloads\Atomic Sub\jfk.es.srt" -Raw -Encoding utf8
  Write-Host $srt
  if ($srt -notmatch 'pa.s') { throw 'Eso no son los subtitulos' }
  if (-not (Get-ChildItem "$datos\modelos\voz\mdx-net\*.onnx")) { throw 'No ha separado la voz' }
  if ((Get-Content "$datos\aprendido.json" -Raw -Encoding utf8) -notmatch 'Kennedy') { throw 'No se apunta los nombres' }
  Start-Sleep 2; Captura '5-subtitulada'

  $otra = Start-Process "$app\python\Atomic Sub.exe" "-I `"$app\escritorio.py`"" -PassThru
  Esperar 'la segunda copia se va' 40 { $otra.HasExited }
  if (@(Proceso).Count -ne 1) { throw 'Abrirla dos veces la duplica' }
  Write-Host 'ok: abrirla dos veces no la duplica'

  # --- clic derecho en el Explorador, con la app abierta
  $pelis = New-Item -ItemType Directory -Force "$env:TEMP\Mis pelis"
  $ff = (Get-ChildItem "$app\python\Lib\site-packages\imageio_ffmpeg\binaries\*.exe").FullName
  foreach ($n in 'uno', 'dos con espacios', 'tres') { & $ff -v error -y -f lavfi -i testsrc2=s=640x360:r=12 -i $flac -shortest "$pelis\$n.mkv" }
  $carpeta = (New-Object -ComObject Shell.Application).NameSpace($pelis.FullName)
  function ClicDerecho($n) {
    $v = @($carpeta.ParseName($n).Verbs() | Where-Object { $_.Name -replace '&' -eq 'Subtitular con Atomic Sub' })
    if ($v.Count -ne 1) { throw "En el menu de $n sale $($v.Count) veces" }
    $v[0].DoIt()
  }
  $habia = (Estado).archivos
  ClicDerecho 'dos con espacios.mkv'
  Esperar 'el clic derecho llega a la app abierta' 30 { (Estado).archivos -eq $habia + 1 }
  Start-Sleep 3; Captura '7-clic-derecho'
  if (@(Proceso).Count -ne 1) { throw 'El clic derecho deja otra copia' }

  Esperar 'baja la version nueva sola' 60 { (Invoke-RestMethod "$url/api/novedad").version -eq '99.0.1' }
  Start-Sleep 62; Captura '10-aviso'   # la pagina mira cada minuto
  Set-Content "$datos\mio.txt" 'mis cosas'
  Remove-Item $escritorio; $antes = (Proceso).Id
  Api novedad @{} | Out-Null
  Start-Sleep 7; Captura '6-actualizando'
  Esperar 'se actualiza y se reabre' 240 { (Ventana) -and (Proceso).Id -ne $antes -and (Estado) }
  if (Test-Path $escritorio) { throw 'Al actualizarse ha vuelto a poner el icono que habia quitado' }

  Esperar 'la vuelve a tener lista' 60 { (Invoke-RestMethod "$url/api/novedad").version -eq '99.0.1' }
  $fecha = Fecha
  (Ventana).CloseMainWindow() | Out-Null
  Esperar 'al cerrar la ventana se actualiza por detras' 120 { (Fecha) -and (Fecha) -ne $fecha -and (Quieto) }
  if (Proceso) { throw 'Al cerrarla se ha vuelto a abrir' }
  if (-not (Test-Path $menu)) { throw 'Ha perdido el acceso directo' }

  if ((Get-Content "$datos\mio.txt") -ne 'mis cosas') { throw 'Ha perdido los datos' }

  # --- la 99 no se ha puesto ninguna de las dos veces (es este mismo instalador): ya no insiste
  Start-Sleep 3
  Abrir
  $n = Invoke-RestMethod "$url/api/novedad"
  if ($n.version -ne '99.0.1' -or $n.sola) { throw "Deberia haberse rendido: $($n | ConvertTo-Json -Compress)" }
  $fecha = Fecha
  (Ventana).CloseMainWindow() | Out-Null
  Esperar 'se cierra' 30 { -not (Proceso) }
  for ($i = 0; $i -lt 30; $i++) { if (-not (Quieto) -or (Fecha) -ne $fecha) { throw 'Insiste una tercera vez' }; Start-Sleep -Milliseconds 500 }
  Write-Host 'ok: a los dos fallos no insiste'
  $r = Get-Content "$datos\registro.txt" -Raw -Encoding utf8
  foreach ($d in "Tengo la $esta; la .ltima publicada es la 99.0.1", 'intento 1\)', 'intento 2\)', 'no se ha instalado \(intento 2 de 2\)') { if ($r -notmatch $d) { throw "Falta en el registro: $d" } }

  # --- clic derecho en varias a la vez, con la app cerrada
  $env:ATOMIC_SUB_VERSIONES = 'http://127.0.0.1:9124/nada.json'
  Start-Sleep 3
  ClicDerecho 'uno.mkv'; ClicDerecho 'dos con espacios.mkv'; ClicDerecho 'tres.mkv'
  Esperar 'varias a la vez, todas en la misma ventana' 60 { (Ventana) -and (Estado).archivos -eq 3 + (Lista).Count }
  Esperar 'solo queda una copia' 30 { @(Proceso).Count -eq 1 }
  Start-Sleep 4; Captura '8-varias'
  if (Get-Process msedge -ErrorAction SilentlyContinue | Where-Object { $_.MainWindowTitle }) { throw 'Ha abierto el navegador' }

  # --- una peli que ya trae subtitulos: no se escucha
  [IO.File]::WriteAllText("$pwd\en.srt", "1`n00:00:01,000 --> 00:00:03,000`nI never thought you would`n`n2`n00:00:03,100 --> 00:00:05,000`ncome back to this house.`n")
  & $ff -v error -y -i "$pelis\uno.mkv" -i en.srt -map 0 -map 1 -c copy -metadata:s:s:0 language=eng trae.mkv
  $a = Subir "$pwd\trae.mkv"
  if ($a.sub -ne 0) { throw 'No ve los subtitulos que trae' }
  Api trabajos @{ archivo = $a.id; pista = 0; sub = 0; idiomas = @('es'); calidad = 'maxima' } | Out-Null
  Esperar 'traduce los que ya trae' 120 { (Ultimo).estado -notin 'cola', 'marcha' }
  $t = Ultimo; $srt = Get-Content "$env:USERPROFILE\Downloads\Atomic Sub\trae.es.srt" -Raw -Encoding utf8; Write-Host $srt
  if ($t.estado -ne 'listo' -or -not $t.traia -or $srt -notmatch 'casa') { throw "No los ha traducido: $($t.error)" }

  # --- unos subtitulos de fuera, desfasados 20 s: la voz es la de jfk, seis veces con silencios distintos
  $trozos = @(); $k = 0; $lineas = @()
  foreach ($h in 3, 7, 2, 9, 4, 6) {
    & $ff -v error -y -f lavfi -t $h -i anullsrc=r=16000:cl=mono -c:a pcm_s16le "s$h.wav"
    $trozos += "file 's$h.wav'", "file 'jfk.wav'"
  }
  & $ff -v error -y -i $flac -ar 16000 -ac 1 -c:a pcm_s16le -t 11 jfk.wav
  [IO.File]::WriteAllText("$pwd\lista.txt", ($trozos -join "`n"))
  & $ff -v error -y -f concat -safe 0 -i lista.txt -c copy hora.wav
  $t0 = 20.0
  foreach ($h in 3, 7, 2, 9, 4, 6) {
    $t0 += $h
    foreach ($f in @(0.3, 2.2, 'And so, my fellow Americans,'), @(3.3, 4.4, 'ask not'), @(5.4, 7.6, 'what your country can do for you,'), @(8.2, 10.5, 'ask what you can do for your country.')) {
      $k++; $lineas += "$k", ('{0:hh\:mm\:ss\,fff} --> {1:hh\:mm\:ss\,fff}' -f [TimeSpan]::FromSeconds($t0 + $f[0]), [TimeSpan]::FromSeconds($t0 + $f[1])), $f[2], ''
    }
    $t0 += 11
  }
  [IO.File]::WriteAllText("$pwd\hora.srt", ($lineas -join "`r`n"))
  $a = Subir "$pwd\hora.wav"; $s = Subir "$pwd\hora.srt"
  if (-not $s.suelto -or $s.idioma -ne 'en') { throw "No entiende el .srt: $($s | ConvertTo-Json -Compress)" }
  Api trabajos @{ archivo = $a.id; pista = 0; suelto = $s.id; idiomas = @('original'); calidad = 'buena' } | Out-Null
  Esperar 'cuadra un .srt desfasado' 60 { (Ultimo).estado -notin 'cola', 'marcha' }
  $c = Ultimo; $hora = Get-Content "$env:USERPROFILE\Downloads\Atomic Sub\hora.en.srt" -Raw -Encoding utf8; Write-Host $c.cuadre; Write-Host $hora.Substring(0, 80)
  if ($c.cuadre -notmatch 'iban (19|20),\d s atrasados' -or $hora -notmatch '00:00:0[23],\d+ -->') { throw "No lo cuadra: $($c.error)" }
  Invoke-RestMethod "$url/api/trabajos/$($c.id)" -Method Delete -Headers @{ 'X-Atomic' = 'sub' } | Out-Null

  # --- los dos idiomas a la vez
  Api trabajos @{ archivo = $t.archivo; pista = 0; sub = 0; idiomas = @('es'); calidad = 'rapida'; dos = $true } | Out-Null
  Esperar 'dos idiomas a la vez' 120 { (Ultimo).estado -notin 'cola', 'marcha' }
  $c = Ultimo; $doble = Get-Content "$env:USERPROFILE\Downloads\Atomic Sub\trae (2).es.srt" -Raw -Encoding utf8; Write-Host $doble
  if ($doble -notmatch '(?s)<i>I never thought.*</i>.*casa') { throw "No van los dos juntos: $($c.error)" }
  Invoke-RestMethod "$url/api/trabajos/$($c.id)" -Method Delete -Headers @{ 'X-Atomic' = 'sub' } | Out-Null

  # --- la carpeta vigilada: lo que habia no se toca, y lo que aun se esta escribiendo espera
  $vig = "$pwd\Vigilada ñ"; mkdir $vig | Out-Null; Copy-Item trae.mkv "$vig\vieja.mkv"
  Api vigilada @{ carpeta = $vig; idiomas = @('es'); calidad = 'rapida' } | Out-Null
  $cuantos = @(Lista | ForEach-Object { $_ }).Count
  $bytes = [IO.File]::ReadAllBytes("$pwd\trae.mkv")
  $escribe = [IO.File]::Open("$vig\nueva.mkv", 'Create', 'Write', 'ReadWrite'); $escribe.Write($bytes, 0, $bytes.Length); $escribe.Flush()
  Start-Sleep 35
  if (@(Lista | ForEach-Object { $_ }).Count -ne $cuantos) { throw 'Ha empezado con un video a medio escribir' }
  $escribe.Close()
  Esperar 'la carpeta vigilada' 120 { Test-Path "$vig\nueva.es.srt" }
  Esperar 'y acaba el trabajo' 30 { (Ultimo).estado -eq 'listo' }
  if (Test-Path "$vig\vieja.es.srt") { throw 'Ha tocado la que ya estaba' }
  $c = Ultimo
  if (@(Lista | ForEach-Object { $_ }).Count -ne $cuantos + 1) { throw 'Ha hecho trabajos de mas' }
  Invoke-RestMethod "$url/api/trabajos/$($c.id)" -Method Delete -Headers @{ 'X-Atomic' = 'sub' } | Out-Null

  # --- oir un trozo y corregirlo
  $w = Invoke-WebRequest "$url/api/trabajos/$($t.id)/oir?ini=1&fin=3"
  if ($w.RawContentLength -lt 50000) { throw 'No se oye el trozo' }
  $antes = (($srt -split "`r?`n") | Select-Object -Skip 2 | Where-Object { $_ }) -join ' '
  Api "trabajos/$($t.id)/dudas" @{ cambios = @(@{ idioma = 'es'; ini = 1; fin = 5; antes = $antes; texto = 'Corregido a mano.' }); vistas = @() } | Out-Null
  if ((Get-Content "$env:USERPROFILE\Downloads\Atomic Sub\trae.es.srt" -Raw -Encoding utf8) -notmatch 'Corregido a mano') { throw 'No guarda lo corregido' }
  Write-Host 'ok: se oye el trozo y guarda lo corregido'

  # --- en segundo plano: al cerrarla sigue junto al reloj, avisa, arranca con Windows y se actualiza sola
  $run = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Run'
  function Arranque { (Get-ItemProperty $run -ErrorAction SilentlyContinue).'Atomic Sub' }
  if (Arranque) { throw 'Arranca con Windows sin que nadie lo pida' }
  Api vigilada @{ carpeta = $vig; idiomas = @('es'); calidad = 'rapida'; fondo = $true } | Out-Null
  if ((Arranque) -ne "`"$app\python\Atomic Sub.exe`" -I `"$app\escritorio.py`" --escondida") { throw "No arranca con Windows: $(Arranque)" }
  ConWindows 0x4E; Start-Sleep 4; [Windows.Forms.SendKeys]::SendWait(' '); Start-Sleep 1; Captura '19-molestar'; [Windows.Forms.SendKeys]::SendWait('{ESC}'); Start-Sleep 1   # quita «No molestar»
  (Ventana).CloseMainWindow() | Out-Null
  Esperar 'al cerrarla se esconde' 15 { (Estado).escondida -and -not (Ventana) }
  Start-Sleep 2; Captura '13-escondida'; $e = EnPantalla 'Sigo aqu.'; Write-Host "aviso al esconderse: $($e.Current.Name)"
  if ((Proceso).PriorityClass -ne 'BelowNormal') { throw 'Escondida tiene que molestar menos' }
  $m = Start-Process "$app\python\python.exe" "-I `"$pwd\windows\menu.py`" `"$app`"" -PassThru -RedirectStandardOutput menu.txt -RedirectStandardError menu-mal.txt
  Start-Sleep 4; Captura '14-menu'; $m.WaitForExit(30000) | Out-Null
  if ((Get-Content menu.txt -Raw) -notmatch "'abrir', 'salir'") { throw "El menu no va: $(Get-Content menu-mal.txt -Raw)" }
  Copy-Item "$pelis\uno.mkv" "$vig\de fondo.mkv"; (Get-Item "$vig\de fondo.mkv").LastWriteTime = Get-Date
  Esperar 'escondida sigue subtitulando' 180 { Test-Path "$vig\de fondo.es.srt" }
  Start-Sleep 4; Captura '15-aviso'
  $e = EnPantalla 'Subt.tulos listos'; Write-Host "aviso al acabar: $($e.Current.Name)"
  $e = EnPantalla '(Mostrar|Show) (iconos ocultos|hidden icons)'; Write-Host "flecha: $($e.Current.Name)"
  if ($e) { $e.GetCurrentPattern([Windows.Automation.InvokePattern]::Pattern).Invoke(); Start-Sleep 3 }
  $e = EnPantalla '^Atomic Sub'; Write-Host "icono: $($e.Current.Name) / $($e.Current.ClassName) / $($e.Current.BoundingRectangle)"
  Captura '18-reloj'
  [Windows.Forms.SendKeys]::SendWait('{ESC}'); Start-Sleep 1
  ConWindows 0x4E; Start-Sleep 4; Captura '17-notificaciones'; [Windows.Forms.SendKeys]::SendWait('{ESC}'); Start-Sleep 1
  Start-Process "$app\python\Atomic Sub.exe" "-I `"$app\escritorio.py`" --escondida" -Wait
  if (Ventana) { throw 'Arrancar con Windows ha abierto la ventana' }
  Start-Process "$app\python\Atomic Sub.exe" "-I `"$app\escritorio.py`"" -Wait
  Esperar 'abrirla la trae' 15 { (Ventana) -and -not (Estado).escondida }
  if ((Proceso).PriorityClass -ne 'Normal') { throw 'Se ha quedado lenta' }
  $c = Ultimo; if ($c.estado -ne 'listo') { throw "De fondo: $($c.error)" }
  Invoke-RestMethod "$url/api/trabajos/$($c.id)" -Method Delete -Headers @{ 'X-Atomic' = 'sub' } | Out-Null
  $cuantos = (Lista).Count

  [IO.File]::WriteAllText("$falsa\nada.json", $json.Replace('99.0.1', '99.0.2'))   # sigue siendo este instalador: lo intenta dos veces
  Proceso | Stop-Process -Force; Start-Sleep 3
  $fecha = Fecha
  Start-Process cmd "/c start `"`" $(Arranque)" -WindowStyle Hidden
  Esperar 'arranca escondida' 60 { (Estado).escondida }
  if (Ventana) { throw 'Ha arrancado con la ventana puesta' }
  Esperar 'se actualiza sola sin que nadie la vea' 240 { (Fecha) -and (Fecha) -ne $fecha -and (Quieto) -and (Estado).escondida }
  Esperar 'y a los dos intentos lo deja' 240 { (Get-Content "$datos\registro.txt" -Raw -Encoding utf8) -match '99\.0\.2 no se ha instalado \(intento 2 de 2\)' -and (Estado).escondida }
  Remove-Item "$falsa\nada.json"
  if (Ventana) { throw 'Al actualizarse ha abierto la ventana' }
  if ((Lista).Count -ne $cuantos) { throw 'Al actualizarse ha perdido la lista' }
  $antes = (Proceso).Id; Start-Sleep 20
  if ((Proceso).Id -ne $antes) { throw 'No para de actualizarse' }
  Start-Process "$app\python\Atomic Sub.exe" "-I `"$app\escritorio.py`"" -Wait
  Esperar 'y se deja abrir' 15 { Ventana }
  Start-Sleep 3; Captura '16-abierta'
  Api vigilada @{ carpeta = '' } | Out-Null
  if (Arranque) { throw 'Sigue arrancando con Windows' }

  # --- cerrar a medias: pregunta, se queda en pausa y luego sigue
  & $ff -v error -y -stream_loop 20 -i $flac larga.flac
  $a = Subir "$pwd\larga.flac"
  Api trabajos @{ archivo = $a.id; pista = 0; habla = 'en'; idiomas = @('original'); calidad = 'rapida' } | Out-Null
  Esperar 'va por la mitad' 120 { (Ultimo).fase -eq 'escuchando' -and (Ultimo).porcentaje -gt 10 }
  (Ventana).CloseMainWindow() | Out-Null
  Start-Sleep 3; Captura '11-cierre'
  if (-not (Proceso) -or -not (Estado)) { throw 'Se ha cerrado sin preguntar' }
  $iba = (Ultimo).porcentaje
  if ((Ultimo).estado -ne 'marcha') { throw 'Ha acabado antes de tiempo: alarga la prueba' }
  (Ventana).CloseMainWindow() | Out-Null
  Esperar 'a la segunda se cierra, y rapido' 8 { -not (Proceso) }
  Abrir
  if ((Lista).Count -ne 3) { throw 'Ha perdido la lista' }
  Esperar 'sigue sola' 60 { (Ultimo).fase -eq 'escuchando' -or (Ultimo).estado -eq 'listo' }
  if ((Ultimo).estado -eq 'marcha' -and (Ultimo).porcentaje -lt 10) { throw "Ha vuelto a empezar: iba por $iba y va por $((Ultimo).porcentaje)" }
  Write-Host "ok: iba por el $iba % y sigue en el $((Ultimo).porcentaje) %"
  # el audio repite la misma frase y Whisper lo reintenta todo: segun lo rapido que vaya la maquina, de 85 a mas de 180 s
  Esperar 'y acaba' 500 { (Ultimo).estado -eq 'listo' }
  Captura '12-lista'
} finally {
  if (Test-Path "$datos\registro.txt") { Write-Host '--- registro'; Get-Content "$datos\registro.txt" -Encoding utf8 }
}
Stop-Process -Id $web.Id -Force
Api vigilada @{ carpeta = $vig; idiomas = @('es'); calidad = 'rapida'; fondo = $true } | Out-Null
if (-not (Arranque)) { throw 'No se ha vuelto a poner' }
Start-Process "$app\unins000.exe" '/VERYSILENT /SUPPRESSMSGBOXES' -Wait
Esperar 'se desinstala' 60 { -not (Test-Path "$app\python") }
Esperar 'no deja los modelos ocupando sitio' 30 { -not (Test-Path $datos) }
if (Arranque) { throw 'Desinstalada, sigue arrancando con Windows' }
if (Test-Path 'HKCU:\Software\Classes\SystemFileAssociations\.mkv\shell\AtomicSub') { throw 'El menu del clic derecho sigue ahi' }
if (-not (Test-Path "$env:USERPROFILE\Downloads\Atomic Sub\jfk.es.srt")) { throw 'Ha borrado los subtitulos' }
Write-Host 'TODO BIEN'
