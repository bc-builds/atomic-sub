"""En segundo plano en Windows: el icono junto al reloj y arrancar con la sesión. Con lo que ya trae pywebview, sin instalar nada más."""
import ctypes
import os
import sys
from pathlib import Path

import actualizar

HAY = sys.platform == "win32" and actualizar.INSTALADA
CLAVE = r"Software\Microsoft\Windows\CurrentVersion\Run"
NOMBRE = "Atomic Sub"   # el instalador lo quita al desinstalar


def orden():
    return f'"{sys.executable}" -I "{actualizar.AQUI / "escritorio.py"}" --escondida'


def arrancar_con_windows(si):
    import winreg
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, CLAVE) as k:
        if si:
            winreg.SetValueEx(k, NOMBRE, 0, winreg.REG_SZ, orden())
        else:
            try:
                winreg.DeleteValue(k, NOMBRE)
            except FileNotFoundError:
                pass


def sin_molestar(si):
    """Escondida, que lo que estés haciendo vaya antes. Lo que lance a partir de ahora, igual."""
    ctypes.windll.kernel32.SetPriorityClass(ctypes.c_void_p(-1), 0x4000 if si else 0x20)


def resumen(bien, mal):
    """(título, texto) del aviso, con los nombres de los que han salido y de los que no."""
    falla = f"Con {'«' + mal[0] + '»' if len(mal) == 1 else f'{len(mal)} vídeos'} no he podido." if mal else ""
    if not bien:
        return "Algo no ha salido", falla + " Ábreme y te digo por qué."
    return "Subtítulos listos", (f"«{bien[0]}»" if len(bien) == 1 else f"{len(bien)} vídeos") + (" / " + falla if falla else "")


def menu(entradas):
    """El menú del icono, en blanco y negro. [(texto, qué hacer)]"""
    from System.Drawing import Color, Font, Pen, SolidBrush
    from System.Drawing.Text import PrivateFontCollection
    from System.Windows.Forms import ContextMenuStrip, Padding, ToolStripMenuItem, ToolStripProfessionalRenderer
    negro, blanco = Color.FromArgb(0, 0, 0), Color.FromArgb(0xED, 0xED, 0xED)
    m, pinta = ContextMenuStrip(), ToolStripProfessionalRenderer()

    def fondo(_, e):   # el de Windows, al pasar por encima, es azul
        marcada = e.Item.Selected
        brocha = SolidBrush(blanco if marcada else negro)
        e.Graphics.FillRectangle(brocha, 0, 0, e.Item.Width, e.Item.Height)
        brocha.Dispose()
        color = negro if marcada else blanco
        if e.Item.ForeColor != color:
            e.Item.ForeColor = color

    def borde(_, e):
        lapiz = Pen(blanco)
        e.Graphics.DrawRectangle(lapiz, 0, 0, e.ToolStrip.Width - 1, e.ToolStrip.Height - 1)
        lapiz.Dispose()

    pinta.RoundedEdges = False
    pinta.RenderMenuItemBackground += fondo
    pinta.RenderToolStripBorder += borde
    m.Renderer, m.BackColor, m.ForeColor, m.ShowImageMargin = pinta, negro, blanco, False
    letras = PrivateFontCollection()
    try:
        letras.AddFontFile(str(actualizar.AQUI / "static" / "fonts" / "JetBrainsMono.ttf"))
        m.Font = Font(letras.Families[0], 10.0)
    except Exception as e:   # con la de Windows también se lee
        print(f"Menú sin su letra: {e}", file=sys.stderr)
    m.Tag = letras   # si se la lleva la basura, el menú se queda sin letra
    for texto, hacer in entradas:
        i = ToolStripMenuItem(texto)
        i.ForeColor, i.Padding = blanco, Padding(4, 5, 4, 5)
        i.Click += lambda *_, h=hacer: h()
        m.Items.Add(i)
    return m


class Bandeja:
    """El icono. «abrir» y «salir» se llaman desde el hilo de la ventana: que no la esperen."""

    def __init__(self, ventana, abrir, salir):
        self.forma, self.icono = ventana.native, None

        def poner():
            from System.Drawing import Icon
            from System.Windows.Forms import MouseButtons, NotifyIcon, SystemInformation
            i = NotifyIcon()
            i.Icon = Icon(str(actualizar.AQUI / "icono.ico"), SystemInformation.SmallIconSize)
            i.Text = "Atomic Sub"
            i.ContextMenuStrip = menu([("Abrir", abrir), ("Salir", salir)])
            i.MouseClick += lambda _, e: abrir() if e.Button == MouseButtons.Left else None
            i.BalloonTipClicked += lambda *_: abrir()
            i.Visible = True
            self.icono = i
        self._en_su_hilo(poner)
        if not self.icono:
            raise RuntimeError("Windows no ha puesto el icono junto al reloj")

    def _en_su_hilo(self, hacer):
        from System import Func, Type
        fallo = []

        def con_cuidado():   # un fallo dentro del hilo de la ventana se la llevaría por delante
            try:
                hacer()
            except Exception as e:
                fallo.append(e)
        self.forma.Invoke(Func[Type](con_cuidado))
        if fallo:
            raise fallo[0]

    def decir(self, titulo, texto):
        from System.Windows.Forms import ToolTipIcon

        def aviso():
            self.icono.ShowBalloonTip(8000, titulo[:60], texto[:250], getattr(ToolTipIcon, "None"))
        self._en_su_hilo(aviso)

    def quitar(self):
        """Sin pasar por el hilo de la ventana, que al cerrar está esperando."""
        self.icono.Visible = False
