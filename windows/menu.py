"""Solo para probar.ps1: abre el menú del icono en pantalla, marca una entrada y comprueba que las dos hacen lo suyo."""
import sys

sys.path.insert(0, sys.argv[1])
import clr

clr.AddReference("System.Windows.Forms")
clr.AddReference("System.Drawing")
import bandeja
from System.Windows.Forms import Application, Form, Timer

hechas = []
m = bandeja.menu([("Abrir", lambda: hechas.append("abrir")), ("Salir", lambda: hechas.append("salir"))])
f = Form()
f.Show()
f.SetDesktopLocation(0, 0)
m.Show(f, 60, 60)
m.Items[1].Select()
t = Timer()
t.Interval = 6000


def fin(*_):
    for i in m.Items:
        i.PerformClick()
    Application.Exit()


t.Tick += fin
t.Start()
Application.Run()
print(hechas)
sys.exit(hechas != ["abrir", "salir"])
