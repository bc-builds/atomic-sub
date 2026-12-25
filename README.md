<img src="static/logo.svg" width="120" alt="Logo de Atomic Sub">

# Atomic Sub

Pone subtítulos a cualquier película escuchándola: sueltas el archivo, la oye en su idioma original y te escribe
los subtítulos en español (o en catalán, inglés, francés, italiano, portugués, alemán, o en el idioma en que hablen).
Funciona en tu ordenador, sin cuentas ni anuncios, y la película no sale de él.

## Abrirla

De la última versión en [Releases](https://github.com/bc-builds/atomic-sub/releases/latest):

- **Windows:** descarga `Atomic-Sub-Instalador-….exe` y ábrelo. Lo lleva todo dentro y no pide permisos de administrador.
- **Mac / Linux:** descomprime el zip y abre `./iniciar.sh`, con Python 3.10 a 3.14. La primera vez instala lo que falta.

En Windows el zip también vale, sin instalar nada: se abre con `iniciar.bat`.

Se abre en su ventana; si no puede, en el navegador (http://localhost:8775). En el navegador tiene que copiar la película para leerla
y los subtítulos van a `Descargas/Atomic Sub`.

## Cómo va

- Los subtítulos se guardan **al lado de la película** con su mismo nombre (`Peli.es.srt`), y así VLC y casi todos los
  reproductores los cogen solos. Nunca pisa un archivo que ya exista.
- «Meterlos dentro» hace además una copia `.mkv` con los subtítulos dentro, sin recomprimir la imagen.
- Si la película ya trae subtítulos en texto, los traduce sin escucharla, que es mucho más rápido. Los que son imagen (Blu-ray, DVD) no los puede leer.
- «Los dos a la vez» pone en el mismo archivo lo que dicen (encima, en cursiva) y la traducción (debajo), cortados por el mismo sitio.
- «Vigilar una carpeta» subtitula solo cada vídeo nuevo que llegue a ella, mientras la app esté abierta. Espera a que acabe de bajar y no toca lo que ya había. En la versión instalada puede seguir en segundo plano: arranca con Windows y se queda junto al reloj.
- ¿Tienes ya unos subtítulos (`.srt`, `.ass`, `.vtt`) pero van desfasados? Suéltalos con la película: mira cuándo hablan y los pone en hora, también si son de una
  copia a otra velocidad (24/25 fps) o con escenas de más o de menos. No transcribe nada, así que tarda alrededor de un minuto y da igual el idioma. Si no son de esa película, lo dice.
  Con pocas frases o casi sin voces claras se le puede escapar un corte.
- Si cierras a medias, al volver a abrirla sigue por donde iba.
- Si la película trae varios audios, marca el que parece el original. Se puede cambiar.
- En Windows, con el instalador: clic derecho en el vídeo → **Subtitular con Atomic Sub** (en Windows 11, dentro de «Mostrar más opciones»).
- Se pueden soltar varias a la vez: van en cola, de una en una.
- Lo ya escuchado se guarda: pedir luego otro idioma solo tarda lo que tarde en traducir.

| Calidad | Modelo | Baja la primera vez |
|---|---|---|
| Rápida | Whisper small | 0,5 GB |
| Buena | Whisper large-v3-turbo | 1,6 GB |
| La mejor | Whisper large-v3 | 3,1 GB |

Traducir pide además el traductor, 3 GB. Con una gráfica **NVIDIA** la usa sola (baja 1,2 GB más la primera vez); con AMD o Intel va con el procesador, más lento.

Los modelos están en `%LOCALAPPDATA%\Atomic Sub` (en Mac y Linux, `~/.atomic-sub`). Se puede borrar esa carpeta para recuperar sitio.

## Versiones automáticas

Con cada cambio en `main`, GitHub Actions (`.github/workflows/version.yml`) monta el instalador y el zip, los prueba en un Windows de verdad
(instala, subtitula, se actualiza y se desinstala) y los publica en **Releases**. Si algo falla, no publica.

La app baja la versión nueva por detrás y la instala al cerrarla. Solo si el repositorio es público: en privado GitHub no deja verla.
La app mira si hay versión nueva al abrirse y cada 6 horas, comprueba su SHA-256 y la pone al cerrarla. A los dos fallos deja de insistir con esa.
Lo que cambia para quien la usa se apunta en `static/novedades.json` con un `n` más alto: sale una vez tras actualizarse.

Con el repositorio clonado no se toca nada: ahí se actualiza con `git pull`.

## Límites

- Traduce frase a frase, sin ver la escena: a veces falla en el tú/usted, el género, los chistes y las frases hechas. Probado con diálogos de películas reales: ni dándole la frase anterior ni con un modelo que ve la escena entera (TranslateGemma 4B) salía mejor.
- Con gente hablando a la vez, música encima o susurros se le escapan cosas. Las canciones, a ratos.
- Los ratos que no oye claros los escucha otra vez con la voz separada de la música, y se queda con lo más seguro. Falla menos (en las pruebas, de 25 a 20 palabras de cada 100). La primera vez que le hace falta baja 67 MB. Separar va siempre con el procesador, también con gráfica. Se puede pedir para toda la película o quitarlo.
- Lo que no ha oído claro lo escucha otra vez; si sigue dudando te lo dice en «Dudas»: ahí oyes el trozo, lo corriges y se guarda en el archivo. Lo que casi seguro es inventado no lo pone.
- Los nombres propios los oye mal: escríbelos en «Nombres que salen». Se los guarda para toda la serie, y se apunta los que corrijas en «Dudas», igual que tus traducciones. Todo en `aprendido.json`, en tu ordenador.
- Si adivina mal el idioma, díselo en «En qué idioma hablan».

## Por dentro

`app.py` (ventana, cola y API), `motor.py` (escuchar, traducir y guardar), `subtitulos.py` (cortar y cuadrar los tiempos), `cuadrar.py` (poner en hora los ajenos),
`aprender.py` (lo que aprende de tus correcciones), `modelos.py` (bajar los modelos), `windows/` (instalador; sus pantallas salen de `windows/arte/generar.js`), `static/` (interfaz; `base.css` es la misma de Atomic Convert y Atomic Elo).

    .venv/bin/python -m unittest discover test

## Créditos

[Whisper](https://github.com/openai/whisper), [faster-whisper](https://github.com/SYSTRAN/faster-whisper), CTranslate2,
[MADLAD-400](https://huggingface.co/google/madlad400-3b-mt) de Google (Apache 2.0), el separador de voz de [Ultimate Vocal Remover](https://github.com/Anjok07/ultimatevocalremovergui) (MIT), FFmpeg y la fuente JetBrains Mono (OFL).
