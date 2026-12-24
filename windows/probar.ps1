# Instala con la interfaz de verdad, subtitula, se actualiza sola y se desinstala. Deja capturas en capturas\
param([string]$Instalador)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Windows.Forms, System.Drawing
Add-Type 'using System;using System.Runtime.InteropServices;public class V{[DllImport("user32.dll")]public static extern bool SetForegroundWindow(IntPtr h);}'
New-Item -ItemType Directory -Force capturas | Out-Null
function Captura($n) {
  $r = [Windows.Forms.Screen]::PrimaryScreen.Bounds
  $b = New-Object Drawing.Bitmap $r.Width, $r.Height
  [Drawing.Graphics]::FromImage($b).CopyFromScreen(0, 0, 0, 0, $b.Size)
  $b.Save("$pwd\capturas\$n.png")
}
function Esperar($que, $s, [scriptblock]$c) {
  for ($i = 0; $i -lt $s * 2; $i++) { if (& $c) { Write-Host "ok: $que ($($i / 2) s)"; return }; Start-Sleep -Milliseconds 500 }
  Captura "fallo"; throw "No ha pasado: $que"
}
$url = 'http://127.0.0.1:8775'
function Estado { try { Invoke-RestMethod "$url/api/estado" -TimeoutSec 3 } catch { $null } }
function Api($ruta, $datos) { Invoke-RestMethod "$url/api/$ruta" -Method Post -Headers @{ 'X-Atomic' = 'sub' } -ContentType application/json -Body ($datos | ConvertTo-Json) }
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
  if (-not $mia) { throw 'No sabe que version es' }

  $flac = "$env:TEMP\jfk.flac"
  Invoke-WebRequest https://raw.githubusercontent.com/SYSTRAN/faster-whisper/master/tests/data/jfk.flac -OutFile $flac
  $a = Invoke-RestMethod "$url/api/subir?nombre=jfk.flac" -Method Post -Headers @{ 'X-Atomic' = 'sub' } -ContentType application/octet-stream -InFile $flac
  Api trabajos @{ archivo = $a.id; pista = 0; idiomas = @('es'); calidad = 'rapida' } | Out-Null
  Esperar 'subtitula' 900 { @(Invoke-RestMethod "$url/api/trabajos")[0].estado -notin 'cola', 'marcha' }
  $t = @(Invoke-RestMethod "$url/api/trabajos")[0]
  if ($t.estado -ne 'listo') { throw "Trabajo: $($t.error)" }
  $srt = Get-Content "$env:USERPROFILE\Downloads\Atomic Sub\jfk.es.srt" -Raw -Encoding utf8
  Write-Host $srt
  if ($srt -notmatch 'pa.s') { throw 'Eso no son los subtitulos' }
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
  Remove-Item $escritorio; $antes = (Proceso).Id
  Api novedad @{} | Out-Null
  Start-Sleep 7; Captura '6-actualizando'
  Esperar 'se actualiza y se reabre' 240 { (Ventana) -and (Proceso).Id -ne $antes -and (Estado) }
  if (Test-Path $escritorio) { throw 'Al actualizarse ha vuelto a poner el icono que habia quitado' }

  Esperar 'la vuelve a tener lista' 60 { (Invoke-RestMethod "$url/api/novedad").version -eq '99.0.1' }
  $fecha = (Get-Item $app\python).CreationTime
  (Ventana).CloseMainWindow() | Out-Null
  Esperar 'al cerrar la ventana se actualiza por detras' 120 { (Test-Path $app\python) -and (Get-Item $app\python).CreationTime -ne $fecha -and -not (Get-Process instalador* -ErrorAction SilentlyContinue) }
  if (Proceso) { throw 'Al cerrarla se ha vuelto a abrir' }
  if (-not (Test-Path $menu)) { throw 'Ha perdido el acceso directo' }

  # --- clic derecho en varias a la vez, con la app cerrada
  $env:ATOMIC_SUB_VERSIONES = 'http://127.0.0.1:9124/nada.json'
  Start-Sleep 3
  ClicDerecho 'uno.mkv'; ClicDerecho 'dos con espacios.mkv'; ClicDerecho 'tres.mkv'
  Esperar 'varias a la vez, todas en la misma ventana' 60 { (Ventana) -and (Estado).archivos -eq 3 }
  Esperar 'solo queda una copia' 30 { @(Proceso).Count -eq 1 }
  Start-Sleep 4; Captura '8-varias'
  if (Get-Process msedge -ErrorAction SilentlyContinue | Where-Object { $_.MainWindowTitle }) { throw 'Ha abierto el navegador' }
} finally {
  if (Test-Path "$datos\registro.txt") { Write-Host '--- registro'; Get-Content "$datos\registro.txt" -Encoding utf8 }
}
Stop-Process -Id $web.Id -Force
Start-Process "$app\unins000.exe" '/VERYSILENT /SUPPRESSMSGBOXES' -Wait
Esperar 'se desinstala' 60 { -not (Test-Path "$app\python") }
Esperar 'no deja los modelos ocupando sitio' 30 { -not (Test-Path $datos) }
if (Test-Path 'HKCU:\Software\Classes\SystemFileAssociations\.mkv\shell\AtomicSub') { throw 'El menu del clic derecho sigue ahi' }
if (-not (Test-Path "$env:USERPROFILE\Downloads\Atomic Sub\jfk.es.srt")) { throw 'Ha borrado los subtitulos' }
Write-Host 'TODO BIEN'
