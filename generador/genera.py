# Copyright (C) 2026 MendiPeak. SPDX-License-Identifier: GPL-2.0-only (usa la biblioteca omfiles, que lleva esa licencia).
"""
Previsión propia de MendiPeak: mezcla varios modelos del tiempo abiertos y la guarda en archivos pequeños para la app.

Uso: python genera.py <carpeta de salida> [--ahora 2026-11-10T00] [--retraso 0]

Pesos y correcciones elegidos comparando 26 días (octubre-diciembre de 2026) con 240 estaciones de la Península y del
lado francés de los Pirineos (NOAA GHCNh, solo para comprobar): ver README.md de esta carpeta.
"""
import argparse
import datetime as dt
import json
import os
import struct
import sys
import time
import zlib
from concurrent.futures import ThreadPoolExecutor

import numpy as np
from scipy.ndimage import distance_transform_edt
from scipy.spatial import cKDTree

from lectura import Pasada, abre, hijo, ultima_pasada

HORAS = 61
"""La red de puntos de la app: longitud = i/16, latitud = j·3/64 (unos 5 km)."""
DX, DY = 1 / 16, 3 / 64
"""Península, Baleares y Pirineos; Canarias; y Europa occidental de fondo: [i0, i1, j0, j1, paso]."""
PENINSULA = (-160, 72, 752, 944, 1)
CANARIAS = (-296, -208, 576, 632, 2)
ANCHA = (-384, 256, 544, 1184, 8)
"""Puntos por lado de cada trozo de la red fina."""
TROZO = 48

HD, A25, ARPEGE = 'meteofrance_arome_france_hd', 'meteofrance_arome_france0025', 'meteofrance_arpege_europe'
ICON, ECMWF = 'dwd_icon_eu_native', 'ecmwf_ifs'
ENS = 'ecmwf_ifs_europe_ensemble_mean'
NOMBRES = {HD: 'AROME 1,3 km (Météo-France)', A25: 'AROME 2,5 km (Météo-France)', ARPEGE: 'ARPEGE (Météo-France)', ICON: 'ICON-EU (DWD)', ECMWF: 'IFS (ECMWF)', ENS: 'IFS, media de 51 escenarios (ECMWF)'}
"""Cada cuántas horas sale, cuánto tarda como poco y hasta dónde llega (horas)."""
SALIDAS = {HD: (3, 3), A25: (3, 3), ARPEGE: (6, 3), ICON: (6, 2), ECMWF: (6, 5), ENS: (6, 6)}
VIENTO = ['wind_u_component_10m', 'wind_v_component_10m', 'wind_gusts_10m']
NECESITA = {
    HD: ['temperature_2m', 'relative_humidity_2m', 'precipitation', *VIENTO],
    A25: ['cloud_cover', 'cape'],
    ARPEGE: ['temperature_2m', 'relative_humidity_2m', 'precipitation', 'cloud_cover', 'cape', *VIENTO],
    ICON: ['temperature_2m', 'relative_humidity_2m', 'precipitation', 'cloud_cover', 'cape', 'freezing_level_height', *VIENTO],
    ECMWF: ['temperature_2m', 'dew_point_2m', 'precipitation', 'cloud_cover', 'cape', *VIENTO],
    ENS: ['precipitation'],
}
"""Cuánto cuenta cada modelo: donde está el francés fino (HD o A25) y donde no llega (el sur, y las últimas horas)."""
PESOS = {
    'temp': ({HD: 0.45, ICON: 0.30, ECMWF: 0.25}, {ICON: 0.5, ARPEGE: 0.3, ECMWF: 0.2}),
    'rocio': ({HD: 0.40, ICON: 0.35, ECMWF: 0.25}, {ICON: 0.5, ARPEGE: 0.25, ECMWF: 0.25}),
    'viento': ({HD: 0.45, ICON: 0.35, ECMWF: 0.20}, {ICON: 0.65, ARPEGE: 0.2, ECMWF: 0.15}),
    'lluvia': ({HD: 0.21, ICON: 0.14, ECMWF: 0.21, ARPEGE: 0.14, ENS: 0.30}, {ICON: 0.21, ECMWF: 0.28, ARPEGE: 0.21, ENS: 0.30}),
    'nube': ({A25: 0.40, ICON: 0.30, ECMWF: 0.30}, {ICON: 0.4, ECMWF: 0.4, ARPEGE: 0.2}),
    'cape': ({A25: 0.35, ICON: 0.30, ECMWF: 0.35}, {ICON: 0.4, ECMWF: 0.4, ARPEGE: 0.2}),
}
"""Lo normal: 6,5 °C menos por kilómetro de subida; el punto de rocío, 2 °C."""
BAJA, BAJA_ROCIO = -0.0065, -0.002
"""
En cimas y crestas no manda el viento de los 10 m del modelo (que ve la montaña mucho más baja y lisa), sino el del aire
libre a esa altitud. Medido en 141 estaciones de montaña de Europa: ver README.md. `ALTURAS`: metros por encima de la
altitud media del sitio (la del archivo «suelo») a las que se guarda; `CIMA`: cuánto cuenta el aire libre según lo que
sobresale el terreno (la app hace la misma cuenta); `LIBRE`: lo que se acelera el viento al pasar por encima.
"""
ALTURAS = (400, 1200, 2400)
NIVELES = (1000, 925, 850, 700, 600, 500)
CIMA = (-1.8, 4.19 / 600)
LIBRE = 1.08
"""Probabilidad de que llueva (0,1 mm en la hora): ver `probabilidad`."""
PROB = (-2.92, 1.85, 2.11)

t_ini = time.time()


def di(*a):
    print(f'[{time.time() - t_ini:5.0f} s]', *a, flush=True)


es = lambda t: 6.1094 * np.exp(17.625 * t / (243.04 + t))


def rocio_de(t, humedad):
    e = np.log(np.clip(humedad, 2, 100) / 100 * es(t) / 6.1094)
    return 243.04 * e / (17.625 - e)


class Zona:
    def __init__(self, i0, i1, j0, j1, paso):
        self.i0, self.j0, self.paso = i0, j0, paso
        self.i, self.j = np.arange(i0, i1 + 1, paso), np.arange(j0, j1 + 1, paso)
        self.nx, self.ny = len(self.i), len(self.j)
        lon, lat = np.meshgrid(self.i * DX, self.j * DY)
        self.lon, self.lat = lon.ravel(), lat.ravel()
        self.n = len(self.lon)


def cuenta_cima(sobresale):
    s = lambda x: 1 / (1 + np.exp(-x))
    llano = s(CIMA[0])  # En llano y en los valles no cuenta nada.
    return np.maximum(0, (s(CIMA[0] + CIMA[1] * np.maximum(sobresale, 0)) - llano) / (1 - llano))


def km(lat, lon):
    return np.stack([lat * 111.2, lon * 111.2 * np.cos(np.radians(40.0))], 1)


# ---------- Cómo se lee cada modelo en los puntos de una zona ----------


class Regular:
    """Mallas de filas y columnas: entre los 4 puntos de alrededor."""

    MALLAS = {A25: (37.5, -12.0, 0.025, 717, 1121), ARPEGE: (20.0, -32.0, 0.1, 521, 741)}

    def __init__(self, modelo, zona):
        s, w, d, filas, cols = self.MALLAS[modelo]
        y, x = (zona.lat - s) / d, (zona.lon - w) / d
        self.fuera = (y < 0) | (x < 0) | (y > filas - 1) | (x > cols - 1)
        y, x = np.clip(y, 0, filas - 1.001), np.clip(x, 0, cols - 1.001)
        self.j, self.i = y.astype(int), x.astype(int)
        self.ty, self.tx = (y - self.j)[:, None], (x - self.i)[:, None]
        self.filas, self.columnas = range(self.j.min(), self.j.max() + 2), range(self.i.min(), self.i.max() + 2)
        lector, _ = abre(f'data/{modelo}/static/HSURF.om')
        z = lector[(slice(self.filas.start, self.filas.stop), slice(self.columnas.start, self.columnas.stop))]
        self.z = self._en(np.where(z < -900, 0, z)[:, :, None])[:, 0]

    def _en(self, a):
        j, i, tx, ty = self.j - self.filas.start, self.i - self.columnas.start, self.tx, self.ty
        v = (a[j, i] * (1 - tx) + a[j, i + 1] * tx) * (1 - ty) + (a[j + 1, i] * (1 - tx) + a[j + 1, i + 1] * tx) * ty
        v[self.fuera] = np.nan
        return v

    def lee(self, pasada, variable, horas):
        return self._en(pasada.ventana(variable, self.filas, self.columnas, horas)).T


class Suelta:
    """Mallas sin filas (ICON) o con filas desiguales (ECMWF): los puntos más cercanos, cada uno según su distancia."""

    def __init__(self, modelo, zona, vecinos=3):
        s, n, w, e = zona.lat.min() - 0.4, zona.lat.max() + 0.4, zona.lon.min() - 0.5, zona.lon.max() + 0.5
        if modelo == ECMWF:
            indice, lat, lon = self._o1280(s, n, w, e)
        else:
            lector, _ = abre(f'data/{modelo}/static/coordinates.om')
            lat, lon = (hijo(lector, k)[:][0] for k in ('lat', 'lon'))
            indice = np.nonzero((lat >= s) & (lat <= n) & (lon >= w) & (lon <= e))[0]
            lat, lon = lat[indice], lon[indice]
        orden = np.argsort(indice)
        indice, self.arbol_en = indice[orden], km(lat[orden], lon[orden])
        d, self.k = cKDTree(self.arbol_en).query(km(zona.lat, zona.lon), k=vecinos)
        # Solo se leen los puntos que hacen falta.
        usados, nuevo = np.unique(self.k, return_inverse=True)
        self.k = nuevo.reshape(self.k.shape)
        self.indice, self.arbol_en = indice[usados], self.arbol_en[usados]
        lector, _ = abre(f'data/{modelo}/static/HSURF.om', bloque=1 << 18)
        z = lector[(slice(0, 1), slice(int(self.indice[0]), int(self.indice[-1]) + 1))][0][self.indice - self.indice[0]]
        self.mar = z < -900
        self.z0 = np.where(self.mar, 0, z)
        self.peso = 1 / (d + 0.5) ** 2
        self.z = None

    def costa(self, tierra):
        """En la costa cuentan más los puntos que son como el sitio: tierra con tierra y mar con mar."""
        p = self.peso * np.where(self.mar[self.k] == tierra[:, None], 0.1, 1)
        self.p = (p / p.sum(1, keepdims=True)).astype('f4')
        self.z = (self.p * self.z0[self.k]).sum(1)

    @staticmethod
    def _o1280(s, n, w, e):
        dy = 180 / (2 * 1280 + 0.5)
        fuera, pos = [], 0
        for y in range(1280):
            nx = 20 + 4 * y
            lat = (1280 - y - 1) * dy + dy / 2
            if s <= lat <= n:
                lon = np.arange(nx) * 360 / nx
                lon = np.where(lon >= 180, lon - 360, lon)
                q = np.nonzero((lon >= w) & (lon <= e))[0]
                fuera.append((pos + q, np.full(len(q), lat), lon[q]))
            pos += nx
        return tuple(np.concatenate(c) for c in zip(*fuera))

    def crudo(self, pasada, variable, horas):
        return pasada.puntos(variable, self.indice, horas)

    def en(self, a):
        out = np.zeros((a.shape[1], len(self.k)), 'f4')
        for n in range(self.k.shape[1]):
            out += (a[self.k[:, n]] * self.p[:, n : n + 1]).T
        return out

    def lee(self, pasada, variable, horas):
        return self.en(self.crudo(pasada, variable, horas))


class Escenarios(Suelta):
    """La media de los 51 escenarios del ECMWF: las mismas filas desiguales, pero solo un recorte de Europa y sin altitudes."""

    S, N, W, E = 33.005, 70.967, -11.0, 37.0

    def __init__(self, zona, vecinos=4):
        dy = 180 / (2 * 1280 + 0.5)
        lat, lon = [], []
        for y in range(1280):
            fila = (1280 - y - 1) * dy + dy / 2
            if self.S - 1e-3 <= fila <= self.N + 1e-3:
                x = np.arange(20 + 4 * y) * 360 / (20 + 4 * y)
                x = np.where(x >= 180, x - 360, x)
                x = np.sort(x[(x >= self.W - 1e-3) & (x <= self.E + 1e-3)])
                lat.append(np.full(len(x), fila))
                lon.append(x)
        lat, lon = np.concatenate(lat), np.concatenate(lon)
        self.puntos = len(lat)
        indice = np.nonzero((lat >= zona.lat.min() - 0.4) & (lat <= zona.lat.max() + 0.4) & (lon >= zona.lon.min() - 0.5) & (lon <= zona.lon.max() + 0.5))[0]
        d, k = cKDTree(km(lat[indice], lon[indice])).query(km(zona.lat, zona.lon), k=vecinos)
        usados, nuevo = np.unique(k, return_inverse=True)
        self.k, self.indice = nuevo.reshape(k.shape), indice[usados]
        p = 1 / (d + 0.5) ** 2
        self.p = (p / p.sum(1, keepdims=True)).astype('f4')
        self.fuera = d[:, 0] > 20

    def crudo(self, pasada, variable, horas):
        lector, _ = abre(pasada.carpeta + variable + '.om')
        if lector.shape[-2] != self.puntos:
            raise RuntimeError(f'La malla de los escenarios ha cambiado: {lector.shape} en vez de {self.puntos}')
        return pasada.puntos(variable, self.indice, horas)

    def en(self, a):
        out = super().en(a)
        out[:, self.fuera] = np.nan
        return out


class Fina:
    """AROME de 0,01°: la media de cada celda de 5 km y cómo cambia con la altitud alrededor."""

    S, W, D, FILAS = 37.5, -12.0, 0.01, 1791
    LADO, MEDIO, LLUVIA = 12, 2, 7

    def __init__(self, zona, pasada, horas):
        self.j = np.round((zona.lat - self.S) / self.D).astype(int)
        self.i = np.round((zona.lon - self.W) / self.D).astype(int)
        self.vale = self.j >= 0
        r = self.LADO + 1
        self.filas = range(max(0, self.j[self.vale].min() - r), self.j.max() + r + 1)
        self.columnas = range(self.i.min() - r, self.i.max() + r + 1)
        lector, _ = abre(f'data/{HD}/static/HSURF.om')
        z = lector[(slice(self.filas.start, self.filas.stop), slice(self.columnas.start, self.columnas.stop))]
        # Los bordes del modelo van inclinados: fuera de ellos no hay datos.
        self.temperatura = self.lee(pasada, 'temperature_2m', horas)
        self.sirve = np.isfinite(self.temperatura).any(2).astype('f8')
        self.tierra = (z > -900) * self.sirve
        self.zz = np.where(z > -900, z, 0) * self.sirve
        n, nt = self._suma(self.sirve, self.MEDIO), self._suma(self.tierra, self.MEDIO)
        self.vale &= n >= (2 * self.MEDIO + 1) ** 2 - 0.5
        self.parte = nt / np.maximum(n, 1)
        z1 = np.where(self.parte >= 0.4, self._suma(self.zz, self.MEDIO) / np.maximum(nt, 1), 0)
        self.z = np.where(self.vale, z1, np.nan)
        self.n = self._suma(self.tierra, self.LADO)
        m = np.maximum(self.n, 1)
        self.zm = self._suma(self.zz, self.LADO) / m
        self.var = self._suma(self.zz**2, self.LADO) / m - self.zm**2

    def _suma(self, a, r):
        """Suma en el cuadrado de 2r+1 celdas alrededor de cada punto."""
        s = np.zeros((a.shape[0] + 1, a.shape[1] + 1))
        np.cumsum(np.cumsum(a, 0), 1, out=s[1:, 1:])
        j, i = self.j - self.filas.start, self.i - self.columnas.start
        j0, j1 = np.clip(j - r, 0, a.shape[0]), np.clip(j + r + 1, 0, a.shape[0])
        i0, i1 = np.clip(i - r, 0, a.shape[1]), np.clip(i + r + 1, 0, a.shape[1])
        return s[j1, i1] - s[j0, i1] - s[j1, i0] + s[j0, i0]

    def media(self, a, r, tierra=False):
        """[horas, puntos]. `tierra`: en los puntos de tierra, solo con las celdas de tierra."""
        n = self._suma(self.sirve, r)
        nt = self._suma(self.tierra, r)
        solo = tierra & (self.parte >= 0.4)
        out = np.empty((a.shape[2], len(self.j)), 'f4')
        for h in range(a.shape[2]):
            v = np.nan_to_num(a[:, :, h]) if np.isfinite(a[:, :, h]).any() else a[:, :, h]
            todo = self._suma(v, r) / np.maximum(n, 1)
            out[h] = np.where(solo, self._suma(v * self.tierra, r) / np.maximum(nt, 1), todo) if tierra else todo
        out[:, ~self.vale] = np.nan
        return out

    def pendiente(self, a, normal):
        """Cuánto cambia por metro de altitud (con pocas cuestas, lo normal)."""
        out = np.empty((a.shape[2], len(self.j)), 'f4')
        m, prudencia = np.maximum(self.n, 1), 60.0**2
        for h in range(a.shape[2]):
            v = np.nan_to_num(a[:, :, h]) * self.tierra
            cov = self._suma(v * self.zz, self.LADO) / m - self.zm * self._suma(v, self.LADO) / m
            out[h] = np.where(self.n >= 30, (cov + prudencia * normal) / (self.var + prudencia), normal)
        out[:, ~self.vale] = np.nan
        out[~np.isfinite(a).any((0, 1))] = np.nan
        return out

    def lee(self, pasada, variable, horas):
        return pasada.ventana(variable, self.filas, self.columnas, horas)


def pendiente_suelta(malla, valores, zona, normal, vecinos=40):
    """Lo mismo que Fina.pendiente con los puntos de una malla más gruesa (donde no llega la fina)."""
    d, k = cKDTree(malla.arbol_en).query(km(zona.lat, zona.lon), k=vecinos)
    prudencia = 60.0**2
    out = np.full((valores.shape[1], zona.n), normal, 'f4')
    for a in range(0, zona.n, 4000):
        q = k[a : a + 4000]
        cerca = ((d[a : a + 4000] < 30) & ~malla.mar[q]).astype('f4')
        n = np.maximum(cerca.sum(1), 1)
        z = malla.z0[q]
        dz = (z - ((z * cerca).sum(1) / n)[:, None]) * cerca
        var = (dz**2).sum(1) / n
        cov = np.einsum('pk,pkh->ph', dz, valores[q]) / n[:, None]
        b = (cov + prudencia * normal) / (var[:, None] + prudencia)
        out[:, a : a + 4000] = np.where(cerca.sum(1)[:, None] >= 6, b, normal).T
    return out


# ---------- Mezcla ----------


def mezcla(campos, pesos, fino):
    """Media con los pesos de cada sitio y hora; si falta un modelo, cuentan los demás. `fino`: 1 donde está el francés fino."""
    con, sin = pesos
    total, suma = 0.0, 0.0
    for m, v in campos.items():
        w = (con.get(m, 0) * fino + sin.get(m, 0) * (1 - fino)).astype('f4')
        bien = np.isfinite(v)
        total = total + np.where(bien, v, 0) * w
        suma = suma + bien * w
    return np.where(suma > 1e-6, total / np.maximum(suma, 1e-6), np.nan).astype('f4')


def lluvia_fuerte(media, campos, pesos, fino, zona):
    """
    La media de varios modelos acierta más dónde llueve, pero reparte demasiado la lluvia fuerte. Donde la media ya dice
    que llueve de verdad (de 0,7 a 2,5 mm), se le va dando el reparto de intensidades que tienen los modelos en 2-3° alrededor.
    """
    con, sin = pesos
    ny, nx = zona.ny, zona.nx
    m2 = media.reshape(-1, ny, nx)
    X = np.array([np.nan_to_num(v) for v in campos.values()]).reshape(len(campos), -1, ny, nx)
    R, P = 18, 9
    borde = np.minimum(np.arange(2 * R + 1), np.arange(2 * R + 1)[::-1]) + 1.0
    forma = borde[:, None] * borde[None]
    out = m2.copy()

    def hora(h):
        if not (m2[h] > 0.7).any():
            return
        suma, peso = np.zeros((ny, nx)), np.zeros((ny, nx))
        for jc in range(0, ny + P, P):
            for ic in range(0, nx + P, P):
                a, b, c, d = max(0, jc - R), min(ny, jc + R + 1), max(0, ic - R), min(nx, ic + R + 1)
                if a >= b or c >= d:
                    continue
                m = m2[h, a:b, c:d]
                if m.max() <= 0.7:
                    peso[a:b, c:d] += forma[a - jc + R : b - jc + R, c - ic + R : d - ic + R]
                    suma[a:b, c:d] += m * forma[a - jc + R : b - jc + R, c - ic + R : d - ic + R]
                    continue
                f = float(fino[h, min(jc, ny - 1) * nx + min(ic, nx - 1)])
                w = np.array([con.get(k, 0) * f + sin.get(k, 0) * (1 - f) for k in campos])
                v = X[:, h, a:b, c:d].reshape(len(w), -1)
                w = np.repeat(w, v.shape[1])
                v = v.ravel()
                orden = np.argsort(v)
                cw = np.cumsum(w[orden])
                cuantil = (cw - w[orden] / 2) / cw[-1]
                puesto = np.empty(m.size)
                puesto[np.argsort(m.ravel(), kind='stable')] = np.arange(m.size)
                p = np.interp((puesto + 0.5) / m.size, cuantil, v[orden]).reshape(m.shape)
                g = forma[a - jc + R : b - jc + R, c - ic + R : d - ic + R]
                suma[a:b, c:d] += p * g
                peso[a:b, c:d] += g
        p = suma / np.maximum(peso, 1e-9)
        t = np.clip((m2[h] - 0.7) / 1.8, 0, 1)
        out[h] = m2[h] * (1 - t) + p * t

    with ThreadPoolExecutor(3) as ex:
        list(ex.map(hora, range(len(m2))))
    return out.reshape(media.shape)


def aire_libre(malla, pasada, horas, z):
    """Viento (m/s) y temperatura del aire libre a cada una de las `ALTURAS` por encima de la altitud `z` de cada punto."""
    pares = [(f'{v}_{p}hPa', p) for p in NIVELES for v in ('geopotential_height', 'temperature', 'wind_u_component', 'wind_v_component')]
    with ThreadPoolExecutor(5) as ex:
        d = dict(zip([n for n, _ in pares], ex.map(lambda n: malla.lee(pasada, n[0], horas), pares)))
    h = [d[f'geopotential_height_{p}hPa'] for p in NIVELES]
    t = [d[f'temperature_{p}hPa'] for p in NIVELES]
    w = [np.hypot(d[f'wind_u_component_{p}hPa'], d[f'wind_v_component_{p}hPa']) for p in NIVELES]
    viento, temperatura = [], []
    for sube in ALTURAS:
        a = (z + sube)[None]
        # Por debajo del primer nivel, su viento y 6,5 °C más por kilómetro.
        v, c = np.where(a <= h[0], w[0], w[-1]), np.where(a <= h[0], t[0] + BAJA * (a - h[0]), t[-1])
        for k in range(len(NIVELES) - 1):
            entre = (a > h[k]) & (a <= h[k + 1])
            f = (a - h[k]) / np.maximum(h[k + 1] - h[k], 1)
            v, c = np.where(entre, w[k] + (w[k + 1] - w[k]) * f, v), np.where(entre, t[k] + (t[k + 1] - t[k]) * f, c)
        falta = ~np.isfinite(h[0] + h[-1])
        viento.append(np.where(falta, np.nan, v).astype('f4'))
        temperatura.append(np.where(falta, np.nan, c).astype('f4'))
    return viento, temperatura


def predictores(media, campos, pesos, fino):
    """De qué depende que llueva: la lluvia de la mezcla y qué parte de los modelos la ven (con las horas de al lado)."""
    raiz = lambda x: np.sqrt(np.clip(np.nan_to_num(x), 0, 9))
    ven = mezcla({m: np.where(np.isfinite(v), (v >= 0.1).astype('f4'), np.nan) for m, v in campos.items() if m != ENS}, pesos, fino)
    return raiz(tres_horas(np.nan_to_num(media))), tres_horas(np.nan_to_num(ven))


def probabilidad(p):
    """De 0 a 100. Los números de `PROB` salen de comparar con lo que midieron las estaciones (ver README.md)."""
    x = PROB[0] + sum(c * v for c, v in zip(PROB[1:], p))
    return 100 / (1 + np.exp(-x))


def tres_horas(a):
    """La media con la hora de antes y la de después: las pendientes cambian poco a poco."""
    c = np.concatenate([a[:1], a, a[-1:]])
    return (c[:-2] + 2 * c[1:-1] + c[2:]) / 4


def suave(x):
    x = np.clip(x, 0, 1)
    return x * x * (3 - 2 * x)


def campos_de(zona, pasadas, horas):
    """Todo lo que lleva la previsión en los puntos de una zona: {dato: [horas, puntos]}."""
    con_fino = zona.paso == 1
    fondo = zona.paso > 2
    mallas = {ARPEGE: Regular(ARPEGE, zona), ECMWF: Suelta(ECMWF, zona, 2 if fondo else 4)}
    if con_fino and ICON in pasadas:
        mallas[ICON] = Suelta(ICON, zona, 3)
    if con_fino and A25 in pasadas:
        mallas[A25] = Regular(A25, zona)
    # En el fondo de lejos basta con el europeo (y ARPEGE para la cota de 0 °C): así se baja mucho menos.
    modelos = [m for m in (ARPEGE, ICON, ECMWF) if m in mallas and m in pasadas and not (fondo and m == ARPEGE)]
    fina = Fina(zona, pasadas[HD], horas) if con_fino and HD in pasadas else None
    escenarios = Escenarios(zona, 2 if fondo else 4) if ENS in pasadas and zona.lat.max() > Escenarios.S else None  # Canarias queda fuera.

    # Altitud a la que vale la temperatura de cada punto.
    z = np.full(zona.n, np.nan)
    if fina:
        z = fina.z.copy()
    grueso = mallas[ICON if ICON in mallas else ECMWF]
    base = np.where(np.isfinite(z), z > 0, (grueso.peso * ~grueso.mar[grueso.k]).sum(1) > 0.5 * grueso.peso.sum(1))
    for m in mallas.values():
        if isinstance(m, Suelta):
            m.costa(base)
    z = np.where(np.isfinite(z), z, grueso.z)

    lee = {}

    def pide(m, v):
        malla = mallas[m]
        lee[m, v] = malla.crudo(pasadas[m], v, horas) if isinstance(malla, Suelta) else malla.lee(pasadas[m], v, horas)

    tareas = [(m, v) for m in modelos for v in NECESITA[m] if v != 'freezing_level_height' or con_fino]
    if fondo:
        tareas.append((ARPEGE, 'temperature_2m'))
    if A25 in mallas:
        tareas += [(A25, v) for v in NECESITA[A25]]
    with ThreadPoolExecutor(5) as ex:
        list(ex.map(lambda t: pide(*t), tareas))
    di('leídos', ', '.join(f'{NOMBRES[m]} {pasadas[m].bajado / 1e6:.0f} MB' for m in mallas if m in pasadas))
    crudo_icon = {v: lee[ICON, v] for v in ('temperature_2m', *VIENTO[:2])} if ICON in modelos else None
    for (m, v), a in list(lee.items()):
        if isinstance(mallas[m], Suelta):
            lee[m, v] = mallas[m].en(a)

    # Dónde y cuándo está el francés fino: va entrando poco a poco desde sus bordes (en unos 80 km) y se va en sus últimas 4 horas.
    dentro = fina.vale if fina else np.isfinite(lee[A25, 'cloud_cover']).any(0) if A25 in mallas else np.zeros(zona.n, bool)
    lejos = distance_transform_edt(np.pad(dentro.reshape(zona.ny, zona.nx), 1, mode='edge'))[1:-1, 1:-1].ravel()
    norte = suave((lejos - 1) / 16)[None]

    def presencia(m, tarde=0):
        if m not in pasadas:
            return np.zeros((len(horas), 1))
        quedan = (int(pasadas[m].salida.timestamp()) + 51 * 3600 - horas) / 3600 + 1
        return (np.clip(quedan / 4, 0, 1) * (horas >= int(pasadas[m].salida.timestamp()) + tarde * 3600))[:, None]

    f_hd = (norte * presencia(HD)).astype('f4') if fina else np.zeros((len(horas), zona.n), 'f4')
    f_hd1 = (norte * presencia(HD, 1)).astype('f4') if fina else f_hd
    f_25 = (norte * presencia(A25, 1)).astype('f4') if A25 in mallas else np.zeros_like(f_hd)

    # Pendientes con la altitud.
    b = np.full((len(horas), zona.n), BAJA, 'f4')
    bw = np.zeros_like(b)
    if crudo_icon:
        b = pendiente_suelta(mallas[ICON], crudo_icon['temperature_2m'], zona, BAJA)
        bw = pendiente_suelta(mallas[ICON], np.hypot(*(crudo_icon[v] for v in VIENTO[:2])), zona, 0.0)
    elif not con_fino and zona.paso == 2:
        # Canarias: entre el suelo y los 3000 m, con lo que dice ARPEGE a 700 hPa.
        t7, z7 = (mallas[ARPEGE].lee(pasadas[ARPEGE], v, horas) for v in ('temperature_700hPa', 'geopotential_height_700hPa'))
        b = np.clip((t7 - lee[ARPEGE, 'temperature_2m']) / np.maximum(500, z7 - mallas[ARPEGE].z), -0.0095, 0.002).astype('f4')
    b = np.where(np.isfinite(b), b, BAJA)
    bw = np.where(np.isfinite(bw), bw, 0)

    T, D, U, V, W, G, L = {}, {}, {}, {}, {}, {}, {}
    if fina:
        t = fina.temperatura
        T[HD] = fina.media(t, fina.MEDIO, True)
        b1 = fina.pendiente(t, BAJA)
        del t, fina.temperatura
        r = fina.media(fina.lee(pasadas[HD], 'relative_humidity_2m', horas), fina.MEDIO, True)
        D[HD] = rocio_de(T[HD], r)
        u, v = (fina.lee(pasadas[HD], k, horas) for k in VIENTO[:2])
        U[HD], V[HD] = fina.media(u, fina.MEDIO), fina.media(v, fina.MEDIO)
        w = np.hypot(u, v)
        del u, v
        W[HD] = fina.media(w, fina.MEDIO)
        bw1 = fina.pendiente(w, 0.0)
        del w
        G[HD] = fina.media(fina.lee(pasadas[HD], VIENTO[2], horas), fina.MEDIO)
        L[HD] = fina.media(fina.lee(pasadas[HD], 'precipitation', horas), fina.LLUVIA)
        f = np.where(np.isfinite(b1), f_hd, 0)
        b = np.where(f > 0, np.nan_to_num(b1) * f + b * (1 - f), b)
        bw = np.where(f > 0, np.nan_to_num(bw1) * f + bw * (1 - f), bw)
        di(f'leído {NOMBRES[HD]} {pasadas[HD].bajado / 1e6:.0f} MB')
    b, bw = tres_horas(b), tres_horas(bw)
    for m in modelos:
        dz = z - mallas[m].z
        t = lee[m, 'temperature_2m']
        d = lee[m, 'dew_point_2m'] if (m, 'dew_point_2m') in lee else rocio_de(t, lee[m, 'relative_humidity_2m'])
        T[m], D[m] = t + b * dz, d + BAJA_ROCIO * dz
        U[m], V[m], G[m], L[m] = lee[m, VIENTO[0]], lee[m, VIENTO[1]], lee[m, VIENTO[2]], np.maximum(0, lee[m, 'precipitation'])
        W[m] = np.hypot(U[m], V[m])

    out = {'suelo': z}
    out['temp'] = mezcla(T, PESOS['temp'], f_hd)
    out['pendiente'] = b
    out['rocio'] = np.maximum(0, out['temp'] - mezcla(D, PESOS['rocio'], f_hd))
    u, v, w = (mezcla(c, PESOS['viento'], f_hd) for c in (U, V, W))
    k = w / np.maximum(np.hypot(u, v), 0.3)  # La fuerza, la media de las fuerzas; la dirección, la de la media de los vientos.
    out['u'], out['v'], out['subida'] = u * k * 3.6, v * k * 3.6, bw * 3600  # km/h, y km/h por kilómetro.
    out['racha'] = np.maximum(mezcla(G, PESOS['viento'], f_hd1), w) * 3.6
    if escenarios:
        L[ENS] = np.maximum(0, escenarios.lee(pasadas[ENS], 'precipitation', horas))
        di(f'leído {NOMBRES[ENS]} {pasadas[ENS].bajado / 1e6:.0f} MB')
    media = mezcla(L, PESOS['lluvia'], f_hd1)
    p = predictores(media, L, PESOS['lluvia'], f_hd1)
    for n, v in enumerate(p):
        out[f'_p{n}'] = v
    out['prob'] = probabilidad(p)
    out['lluvia'] = lluvia_fuerte(np.nan_to_num(media), L, PESOS['lluvia'], f_hd1, zona)
    for dato, variable in (('nube', 'cloud_cover'), ('cape', 'cape')):
        out[dato] = mezcla({m: lee[m, variable] for m in (*modelos, *([A25] if A25 in mallas else []))}, PESOS[dato], f_25)
    if (ICON, 'freezing_level_height') in lee:
        out['cero'] = lee[ICON, 'freezing_level_height']
    else:
        out['cero'] = cota_cero(mallas[ARPEGE], pasadas[ARPEGE], horas, lee[ARPEGE, 'temperature_2m'], [850, 700, 500] if fondo else [925, 850, 700, 600, 500])
    # El aire libre por encima del terreno: lo que se separa del viento y la temperatura de abajo llevados a esa altitud.
    alto = ICON if ICON in modelos else ARPEGE
    antes = pasadas[alto].bajado
    viento, temperatura = aire_libre(mallas[alto], pasadas[alto], horas, z)
    for n, sube in enumerate(ALTURAS):
        out[f'alto_v{n}'] = (LIBRE * viento[n] - w) * 3.6
        out[f'alto_t{n}'] = temperatura[n] - (out['temp'] + b * sube)
    # Para las versiones de la app que aún no leen «alto»: que su cuenta (2 · subida · kilómetros) dé lo mismo a 700 m.
    a, c = (out[f'alto_v{n}'] for n in (0, 1))
    out['subida'] = np.where(np.isfinite(a), cuenta_cima(700) * (a + (c - a) * 300 / 800) / 1.4, out['subida'])
    di(f'aire libre: {NOMBRES[alto]} {(pasadas[alto].bajado - antes) / 1e6:.0f} MB')
    # Donde una hora no tenga dato (la primera de una pasada recién salida), el de la siguiente.
    for dato, a in out.items():
        if a.ndim == 2:
            for h in range(len(a) - 2, -1, -1):
                a[h] = np.where(np.isfinite(a[h]), a[h], a[h + 1])
            for h in range(1, len(a)):
                a[h] = np.where(np.isfinite(a[h]), a[h], a[h - 1])
            if not np.isfinite(a).all():
                raise RuntimeError(f'{dato}: {np.mean(~np.isfinite(a)):.1%} sin dato')
    return out


def cota_cero(malla, pasada, horas, t_suelo, niveles):
    """Altitud de los 0 °C con las temperaturas de ARPEGE a varias alturas: la más alta en que se cruza."""
    pares = [(f'{v}_{p}hPa', p) for p in niveles for v in ('temperature', 'geopotential_height')]
    with ThreadPoolExecutor(5) as ex:
        d = dict(zip([n for n, _ in pares], ex.map(lambda n: malla.lee(pasada, n[0], horas), pares)))
    t = [t_suelo] + [d[f'temperature_{p}hPa'] for p in niveles]
    z = [np.broadcast_to(malla.z, t_suelo.shape)] + [d[f'geopotential_height_{p}hPa'] for p in niveles]
    out = np.zeros_like(t_suelo)
    for k in range(len(t) - 1):
        cruza = (t[k] > 0) & (t[k + 1] <= 0) & (z[k + 1] > z[k])
        out = np.where(cruza, z[k] + (z[k + 1] - z[k]) * t[k] / np.maximum(t[k] - t[k + 1], 1e-3), out)
    return np.where(np.isfinite(t_suelo), out, np.nan)


# ---------- Archivos ----------

"""Cómo se guarda cada dato: archivo → [(dato, a número entero)]. La app hace lo contrario (src/weather/ownForecast.ts)."""
ARCHIVOS = {
    'temp': [('temp', lambda a: a / 0.25), ('pendiente', lambda a: np.clip(a * 1000, -15, 15) / 0.75)],
    'rocio': [('rocio', lambda a: np.sqrt(np.clip(a, 0, 60)) * 12)],
    'viento': [('u', lambda a: a / 1.5), ('v', lambda a: a / 1.5), ('subida', lambda a: np.clip(a, -60, 60) / 3)],
    'racha': [('racha', lambda a: a / 2)],
    'lluvia': [('lluvia', lambda a: np.sqrt(np.where(a < 0.05, 0, a)) * 20)],
    'nube': [('nube', lambda a: np.clip(a, 0, 100) / 4)],
    'cape': [('cape', lambda a: np.sqrt(np.where(a < 100, 0, np.minimum(a, 9000))) / 1.5)],
    'cero': [('cero', lambda a: np.clip(a, 0, 6000) / 40)],
    'prob': [('prob', lambda a: np.clip(a, 0, 100) / 5)],
    'alto': [(f'alto_v{n}', lambda a: np.clip(a, -100, 200) / 3) for n in range(len(ALTURAS))] + [(f'alto_t{n}', lambda a: np.clip(a, -20, 20) / 0.5) for n in range(len(ALTURAS))],
}


def comprime(a):
    """[horas, filas, columnas] de enteros → la diferencia con la hora de antes y con los vecinos, en bytes, y zlib."""
    a = a.astype(np.int32)
    d = a.copy()
    d[1:] -= a[:-1]
    e = d.copy()
    e[:, :, 1:] -= d[:, :, :-1]
    f = e.copy()
    f[:, 1:] -= e[:, :-1]
    z = ((f << 1) ^ (f >> 31)).ravel().astype(np.uint32)
    # Un byte por número; los que no caben (255 o más), 255 y luego dos bytes.
    pocos = z < 255
    lon = np.where(pocos, 1, 3)
    pos = np.cumsum(lon) - lon
    b = np.zeros(int(lon.sum()), np.uint8)
    b[pos] = np.where(pocos, z, 255)
    g = pos[~pocos]
    b[g + 1], b[g + 2] = z[~pocos] & 255, z[~pocos] >> 8
    c = zlib.compressobj(9, zlib.DEFLATED, -15)
    return c.compress(b.tobytes()) + c.flush()


def guarda(carpeta, nombre, partes):
    """Una cabecera con lo que ocupa cada parte y las partes, una detrás de otra."""
    trozos = [comprime(p) for p in partes]
    datos = struct.pack(f'<{len(trozos) + 1}I', len(trozos), *map(len, trozos)) + b''.join(trozos)
    with open(os.path.join(carpeta, nombre), 'wb') as f:
        f.write(datos)
    return len(datos)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('salida')
    ap.add_argument('--ahora', help='para probar con el pasado')
    ap.add_argument('--sin', default='', help='modelos que no se usan, para probar')
    ap.add_argument('--zonas', default='peninsula,canarias,ancha')
    ap.add_argument('--crudo', default='', help='si: guarda también los números sin comprimir; solo: nada más que eso (para comprobarlos)')
    arg = ap.parse_args()
    ahora = dt.datetime.fromisoformat(arg.ahora).replace(tzinfo=dt.timezone.utc) if arg.ahora else dt.datetime.now(dt.timezone.utc)
    pasadas = {}
    for m, (cada, retraso) in SALIDAS.items():
        if m in arg.sin.split(','):
            continue
        p = ultima_pasada(m, ahora, cada, 0 if arg.ahora else retraso, NECESITA[m], 6)
        if p:
            pasadas[m] = p
        di(NOMBRES[m], p.salida.strftime('%d/%m %H UTC') if p else 'NO DISPONIBLE')
    if ECMWF not in pasadas or ARPEGE not in pasadas:
        sys.exit('Faltan los modelos de base: se deja la previsión anterior.')
    # Una pasada vieja engañaría más de lo que ayuda.
    for m, p in list(pasadas.items()):
        if ahora - p.salida > dt.timedelta(hours=30):
            di('demasiado vieja:', NOMBRES[m])
            del pasadas[m]
    t0 = int(ahora.timestamp()) // 3600 * 3600 - (0 if arg.ahora else 3600)
    horas = t0 + 3600 * np.arange(HORAS)
    ident = dt.datetime.fromtimestamp(int(ahora.timestamp()), dt.timezone.utc).strftime('%Y%m%d%H%M')
    carpeta = os.path.join(arg.salida, ident)
    os.makedirs(carpeta, exist_ok=True)

    zonas = {n: Zona(*z) for n, z in (('peninsula', PENINSULA), ('canarias', CANARIAS), ('ancha', ANCHA)) if n in arg.zonas.split(',')}
    datos = {}
    for n, z in zonas.items():
        di('zona', n, z.n, 'puntos')
        datos[n] = campos_de(z, pasadas, horas)
    # El fondo lleva, en los puntos que comparte con las otras zonas, lo mismo que ellas.
    if 'ancha' in zonas:
        a = zonas['ancha']
        for n in ('peninsula', 'canarias'):
            if n not in zonas:
                continue
            z = zonas[n]
            jj, ii = np.meshgrid(np.nonzero(np.isin(a.j, z.j))[0], np.nonzero(np.isin(a.i, z.i))[0], indexing='ij')
            jz, iz = np.searchsorted(z.j, a.j[jj]), np.searchsorted(z.i, a.i[ii])
            for dato, v in datos['ancha'].items():
                v[..., (jj * a.nx + ii).ravel()] = datos[n][dato][..., (jz * z.nx + iz).ravel()]

    mallas, total = [], 0
    for n, z in zonas.items():
        if arg.crudo:
            np.savez(os.path.join(carpeta, n + '.npz'), **datos[n])
        if arg.crudo == 'solo':
            continue
        trozos = [(n, slice(0, z.ny), slice(0, z.nx), 1)]
        if n == 'peninsula':
            # De lejos, uno de cada dos puntos en un solo archivo; de cerca, todos, por trozos.
            trozos = [('media', slice(0, z.ny, 2), slice(0, z.nx, 2), 2)]
            trozos += [(f'{x // TROZO}-{y // TROZO}', slice(y, y + TROZO), slice(x, x + TROZO), 1) for y in range(0, z.ny, TROZO) for x in range(0, z.nx, TROZO)]
        for nombre, sy, sx, k in trozos:
            ok = lambda a: a.reshape(-1, z.ny, z.nx)[:, sy, sx]
            j, i = z.j[sy], z.i[sx]
            mallas.append({'id': nombre, 'paso': z.paso * k, 'i0': int(i[0]), 'j0': int(j[0]), 'nx': len(i), 'ny': len(j)})
            total += guarda(carpeta, f'suelo-{nombre}.bin', [np.round(ok(datos[n]['suelo']) / 5)])
            for archivo, partes in ARCHIVOS.items():
                total += guarda(carpeta, f'{archivo}-{nombre}.bin', [np.round(f(ok(datos[n][dato]))) for dato, f in partes])
    ficha = {
        'version': 1,
        'id': ident,
        't0': int(t0),
        'horas': HORAS,
        'modelos': [{'nombre': NOMBRES[m], 'salida': p.salida.strftime('%Y-%m-%dT%H:%MZ')} for m, p in pasadas.items()],
        'mallas': mallas,
        'archivos': list(ARCHIVOS),
        'fuentes': 'Météo-France, DWD y ECMWF, a través de Open-Meteo (CC BY 4.0); datos mezclados y corregidos por MendiPeak',
    }
    with open(os.path.join(arg.salida, 'ultima.json'), 'w') as f:
        json.dump(ficha, f, ensure_ascii=False, separators=(',', ':'))
    di(f'listo: {len(mallas)} mallas, {total / 1e6:.1f} MB; bajados {sum(p.bajado for p in pasadas.values()) / 1e6:.0f} MB')


if __name__ == '__main__':
    main()
