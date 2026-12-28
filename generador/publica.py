# Copyright (C) 2026 MendiPeak. SPDX-License-Identifier: GPL-2.0-only
"""
Prepara la carpeta que se publica: la web y, dentro, la previsión del tiempo.

Si la previsión nueva falla o sale rara, se queda la que ya estaba publicada. La anterior se deja también, para quien
tenga la app abierta cuando sale la nueva.
"""
import argparse
import json
import os
import shutil
import struct
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor

import requests

AQUI = os.path.dirname(os.path.abspath(__file__))
RAIZ = os.path.dirname(AQUI)
WEB = 'https://ninigo99.github.io/mendiapp-web/prevision/'
ARCHIVOS = ['suelo', 'temp', 'rocio', 'viento', 'racha', 'lluvia', 'nube', 'cape', 'cero']
"""Con una previsión más nueva que esto (segundos) no se hace otra al cambiar la web."""
RECIENTE = 3.5 * 3600

http = requests.Session()


def aviso(texto):
    print(f'::warning::{texto}', flush=True)


def pide(ruta):
    for n in range(3):
        try:
            r = http.get(WEB + ruta, timeout=30)
            if r.status_code == 404:
                return None
            r.raise_for_status()
            return r.content
        except requests.RequestException:
            if n == 2:
                raise
            time.sleep(2 + 3 * n)


def revisa(carpeta):
    """La ficha y todos sus archivos, enteros."""
    with open(os.path.join(carpeta, 'ultima.json')) as f:
        ficha = json.load(f)
    ids = {m['id'] for m in ficha['mallas']}
    if not {'ancha', 'media', 'canarias'} <= ids or len(ids) < 20:
        raise RuntimeError(f'faltan zonas: {sorted(ids)}')
    for m in ficha['mallas']:
        for a in ARCHIVOS:
            with open(os.path.join(carpeta, ficha['id'], f'{a}-{m["id"]}.bin'), 'rb') as f:
                datos = f.read()
            n = struct.unpack_from('<I', datos)[0]
            if not 1 <= n <= 3 or len(datos) != 4 * (n + 1) + sum(struct.unpack_from(f'<{n}I', datos, 4)):
                raise RuntimeError(f'archivo estropeado: {a}-{m["id"]}')
    return ficha


def baja_publicada(carpeta):
    """La previsión que hay ahora en la web, o None."""
    try:
        cruda = pide(f'ultima.json?t={int(time.time())}')
        if not cruda:
            return None
        ficha = json.loads(cruda)
        os.makedirs(os.path.join(carpeta, ficha['id']), exist_ok=True)

        def uno(nombre):
            datos = pide(f'{ficha["id"]}/{nombre}')
            if datos is None:
                raise RuntimeError(f'no está {nombre}')
            with open(os.path.join(carpeta, ficha['id'], nombre), 'wb') as f:
                f.write(datos)

        with ThreadPoolExecutor(12) as ex:
            list(ex.map(uno, [f'{a}-{m["id"]}.bin' for m in ficha['mallas'] for a in ARCHIVOS]))
        with open(os.path.join(carpeta, 'ultima.json'), 'wb') as f:
            f.write(cruda)
        return revisa(carpeta)
    except Exception as e:
        aviso(f'No se ha podido recuperar la previsión publicada: {e}')
        shutil.rmtree(carpeta, ignore_errors=True)
        return None


def haz_nueva(carpeta):
    for n in range(2):
        shutil.rmtree(carpeta, ignore_errors=True)
        r = subprocess.run([sys.executable, os.path.join(AQUI, 'genera.py'), carpeta], timeout=600)
        if r.returncode == 0:
            try:
                return revisa(carpeta)
            except Exception as e:
                aviso(f'La previsión nueva no vale: {e}')
        if n == 0:
            time.sleep(30)
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('sitio')
    ap.add_argument('--aprovecha', action='store_true')
    arg = ap.parse_args()
    trabajo = os.path.abspath(arg.sitio) + '-trabajo'
    vieja_en, nueva_en = os.path.join(trabajo, 'vieja'), os.path.join(trabajo, 'nueva')
    os.makedirs(trabajo, exist_ok=True)

    vieja = baja_publicada(vieja_en)
    if vieja:
        print('publicada ahora:', vieja['id'], flush=True)
    nueva = None
    if not (arg.aprovecha and vieja and time.time() - vieja['t0'] < RECIENTE):
        nueva = haz_nueva(nueva_en)
        if not nueva:
            aviso('No se ha podido hacer la previsión nueva: se queda la anterior.')

    # `generador` va también en la web: es el código libre con el que se hace la previsión.
    shutil.copytree(RAIZ, arg.sitio, ignore=shutil.ignore_patterns('.git', '.github', '__pycache__'))
    destino = os.path.join(arg.sitio, 'prevision')
    for ficha, origen in ((vieja, vieja_en), (nueva, nueva_en)):
        if ficha:
            shutil.copytree(os.path.join(origen, ficha['id']), os.path.join(destino, ficha['id']), dirs_exist_ok=True)
            shutil.copy(os.path.join(origen, 'ultima.json'), destino)
    print('se publica:', (nueva or vieja or {}).get('id', 'sin previsión'), flush=True)


if __name__ == '__main__':
    main()
