# Copyright (C) 2026 MendiPeak. SPDX-License-Identifier: GPL-2.0-only (usa la biblioteca omfiles, que lleva esa licencia).
"""Lee trozos de los archivos abiertos de Open-Meteo en Amazon S3 (CC BY 4.0) sin bajarlos enteros."""
import collections
import datetime as dt
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import requests
from fsspec.spec import AbstractFileSystem
from omfiles import OmFileReader

BASE = 'https://openmeteo.s3.amazonaws.com/'


class Remoto(AbstractFileSystem):
    """Un archivo de internet leído por bloques, guardando los últimos."""

    cachable = False

    def __init__(self, bloque=1 << 20, guarda=48, **k):
        super().__init__(**k)
        self.bloque, self.guarda = bloque, guarda
        self.bloques = collections.OrderedDict()
        self.http = requests.Session()
        self.tam = {}
        self.bajado = 0
        self.turno = threading.Lock()

    @classmethod
    def _strip_protocol(cls, path):
        return path

    def _pide(self, metodo, url, **k):
        for n in range(4):
            try:
                r = self.http.request(metodo, url, timeout=60, **k)
                r.raise_for_status()
                return r
            except requests.HTTPError as e:
                if e.response is not None and e.response.status_code in (403, 404):
                    raise
                if n == 3:
                    raise
            except requests.RequestException:
                if n == 3:
                    raise
            time.sleep(1 + 2 * n)

    def info(self, path, **k):
        if path not in self.tam:
            self.tam[path] = int(self._pide('HEAD', path).headers['Content-Length'])
        return {'name': path, 'size': self.tam[path], 'type': 'file'}

    def cat_file(self, path, start=None, end=None, **k):
        tam = self.info(path)['size']
        start = start or 0
        end = min(tam, tam if end is None else end)
        b0, b1 = start // self.bloque, (end - 1) // self.bloque
        with self.turno:
            faltan = [b for b in range(b0, b1 + 1) if (path, b) not in self.bloques]
            if faltan:
                a, b = faltan[0], faltan[-1]
                datos = self._pide('GET', path, headers={'Range': f'bytes={a * self.bloque}-{min(tam, (b + 1) * self.bloque) - 1}'}).content
                self.bajado += len(datos)
                for i in range(a, b + 1):
                    self.bloques[(path, i)] = datos[(i - a) * self.bloque : (i - a + 1) * self.bloque]
            todo = b''.join(self.bloques[(path, b)] for b in range(b0, b1 + 1))
            while len(self.bloques) > self.guarda:
                self.bloques.popitem(last=False)
        return todo[start - b0 * self.bloque : end - b0 * self.bloque]

    _cat_file = cat_file


def abre(ruta, **k):
    f = Remoto(**k)
    return OmFileReader.from_fsspec(f, BASE + ruta), f


def existe(ruta):
    r = requests.head(BASE + ruta, timeout=30)
    return r.status_code == 200


def hijo(lector, nombre):
    for i in range(lector.num_children):
        c = lector.get_child_by_index(i)
        if c.name == nombre:
            return c
    return None


class Pasada:
    """Una pasada (una hora de salida) de un modelo."""

    def __init__(self, modelo, salida):
        self.modelo, self.salida = modelo, salida
        self.carpeta = f'data_run/{modelo}/{salida:%Y/%m/%d}/{salida:%H%M}Z/'
        self.bajado = 0

    def _horas(self, lector, horas):
        """En qué lugar del archivo está cada hora pedida (-1: no está). Cada dato empieza en una hora distinta."""
        t = np.asarray(hijo(lector, 'time')[:]).astype(np.int64)
        k = np.searchsorted(t, horas)
        k[k >= len(t)] = 0
        return np.where(t[k] == horas, k, -1)

    def ventana(self, variable, filas, columnas, horas, partes=4):
        """Mallas regulares: [filas, columnas, horas], por partes a la vez."""
        cortes = np.linspace(filas.start, filas.stop, partes + 1).astype(int)

        def parte(n):
            lector, f = abre(self.carpeta + variable + '.om', guarda=24)
            k = self._horas(lector, horas)
            datos = lector[(slice(int(cortes[n]), int(cortes[n + 1])), slice(columnas.start, columnas.stop), slice(0, lector.shape[-1]))]
            self.bajado += f.bajado
            out = datos[:, :, np.maximum(k, 0)].astype('f4')
            out[:, :, k < 0] = np.nan
            return out

        with ThreadPoolExecutor(partes) as ex:
            return np.concatenate(list(ex.map(parte, range(partes))), 0)

    def puntos(self, variable, indices, horas, partes=6, hueco=600):
        """Mallas sin filas ni columnas (ICON, ECMWF): [puntos, horas] de los índices pedidos (ordenados)."""
        cortes = np.nonzero(np.diff(indices) > hueco)[0] + 1
        # Con muchos tramos cortos y separados, bloques pequeños: se baja menos de lo que no hace falta.
        bloque = 1 << 15 if len(indices) / (len(cortes) + 1) < 200 else 1 << 17
        tramos = np.split(np.arange(len(indices)), cortes)
        grupos = [g for g in np.array_split(np.arange(len(tramos)), partes) if len(g)]
        out = np.full((len(indices), len(horas)), np.nan, 'f4')

        def parte(grupo):
            lector, f = abre(self.carpeta + variable + '.om', bloque=bloque, guarda=16)
            k = self._horas(lector, horas)
            for t in grupo:
                q = tramos[t]
                a, b = int(indices[q[0]]), int(indices[q[-1]]) + 1
                datos = lector[(slice(0, 1), slice(a, b), slice(0, lector.shape[-1]))][0]
                sel = datos[indices[q] - a][:, np.maximum(k, 0)]
                out[q] = np.where(k >= 0, sel, np.nan)
            self.bajado += f.bajado

        with ThreadPoolExecutor(partes) as ex:
            list(ex.map(parte, grupos))
        return out


def ultima_pasada(modelo, ahora, cada, retraso, variables, intentos=5):
    """La pasada más reciente que ya está entera (con todos los datos que hacen falta)."""
    t = ahora - dt.timedelta(hours=retraso)
    t = t.replace(minute=0, second=0, microsecond=0) - dt.timedelta(hours=t.hour % cada)
    for _ in range(intentos):
        p = Pasada(modelo, t)
        with ThreadPoolExecutor(8) as ex:
            if all(ex.map(lambda v: existe(p.carpeta + v + '.om'), variables)):
                return p
        t -= dt.timedelta(hours=cada)
    return None
