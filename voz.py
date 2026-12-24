"""Separar la voz de la música y el ruido, con un modelo pequeño (MDX-Net, de Ultimate Vocal Remover) y sin nada más que numpy y onnxruntime."""
import numpy as np

RITMO = 44100
VENTANA, SALTO, BANDAS, CUADROS = 7680, 1024, 3072, 256   # con lo que se entrenó
AJUSTE = 1.021
TROZO = SALTO * (CUADROS - 1)
MARGEN = VENTANA // 2           # los bordes de cada trozo salen peor: se tiran y se solapan
UTIL = TROZO - 2 * MARGEN


class Separador:
    def __init__(self, ruta, hilos):
        import onnxruntime
        o = onnxruntime.SessionOptions()
        o.intra_op_num_threads = hilos
        self.red = onnxruntime.InferenceSession(str(ruta), o, providers=["CPUExecutionProvider"])
        self.forma = np.hanning(VENTANA + 1)[:-1].astype(np.float32)
        peso = np.zeros(TROZO + VENTANA, np.float32)
        for i in range(CUADROS):
            peso[i * SALTO:i * SALTO + VENTANA] += self.forma ** 2
        self.peso = np.maximum(peso, 1e-8)

    def _trozo(self, x):
        """(2, TROZO) → lo mismo, solo con la voz."""
        if np.abs(x).max() < 1e-3:   # silencio: nada que separar
            return np.zeros_like(x)
        y = np.pad(x, ((0, 0), (MARGEN, MARGEN)), mode="reflect")
        cuadros = np.lib.stride_tricks.sliding_window_view(y, VENTANA, axis=1)[:, ::SALTO]
        e = np.fft.rfft(cuadros * self.forma, axis=2)[:, :, :BANDAS].transpose(0, 2, 1)
        entra = np.stack([e[0].real, e[0].imag, e[1].real, e[1].imag])[None].astype(np.float32)
        entra[:, :, :3] = 0
        s = self.red.run(None, {self.red.get_inputs()[0].name: entra})[0][0]
        e = np.zeros((2, CUADROS, VENTANA // 2 + 1), np.complex64)
        e[0, :, :BANDAS], e[1, :, :BANDAS] = (s[0] + 1j * s[1]).T, (s[2] + 1j * s[3]).T
        f = np.fft.irfft(e, VENTANA, axis=2).astype(np.float32) * self.forma
        sale = np.zeros((2, TROZO + VENTANA), np.float32)
        for i in range(CUADROS):
            sale[:, i * SALTO:i * SALTO + VENTANA] += f[:, i]
        return (sale / self.peso)[:, MARGEN:-MARGEN] * AJUSTE

    def pasar(self, leer):
        """Va dando la voz (2, n) según lee. leer(n): hasta n muestras (2, n) a 44,1 kHz; menos, si se acaba. Así una peli no ocupa gigas."""
        cola = np.zeros((2, MARGEN), np.float32)
        while True:
            x = leer(TROZO - cola.shape[1])
            junto = np.concatenate([cola, x], 1)
            queda = junto.shape[1] - MARGEN     # lo que hay de verdad desde donde toca
            if queda <= 0:
                return
            entero = np.pad(junto, ((0, 0), (0, TROZO - junto.shape[1])))
            yield self._trozo(entero)[:, MARGEN:MARGEN + min(UTIL, queda)]
            if queda <= UTIL:
                return
            cola = junto[:, UTIL:]
