"""Arranque de la versión instalada: sin consola, con lo que se escriba en un registro."""
import ctypes
import os
import sys
import traceback
from pathlib import Path

AQUI = Path(__file__).resolve().parent
sys.path.insert(0, str(AQUI))
registro = Path(os.environ.get("ATOMIC_SUB_DATOS") or Path(os.environ["LOCALAPPDATA"]) / "Atomic Sub") / "registro.txt"
try:
    registro.parent.mkdir(parents=True, exist_ok=True)
    modo = "w" if registro.exists() and registro.stat().st_size > 200_000 else "a"
    sys.stdout = sys.stderr = open(registro, modo, encoding="utf-8", errors="replace", buffering=1)
except OSError:
    sys.stdout = sys.stderr = open(os.devnull, "w")
try:
    ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("AtomicSub.App")   # el de los accesos directos: así se puede anclar
    import app
    app.main()
except BaseException as e:
    if not isinstance(e, SystemExit) or e.code:
        traceback.print_exc()
        ctypes.windll.user32.MessageBoxW(None, f"No he podido arrancar.\n\nEl detalle está en:\n{registro}", "Atomic Sub", 0x10)
        raise
