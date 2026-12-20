#!/usr/bin/env python3
"""Mide la latencia de endpoints GET públicos (RNF-01: búsqueda y listados en menos de 2 s).

Uso:
  python3 scripts/medir_latencia.py [--base URL] [--reps N] [--json]

Solo usa la biblioteca estándar. Cada URL se pide N veces en secuencia (sin concurrencia) y se
reportan mediana, máximo, código HTTP y tamaño de la respuesta. Mide el tiempo total de la
petición (DNS, TLS, servidor y descarga del cuerpo) desde la máquina donde corre el script.
"""
import argparse
import json
import platform
import statistics
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone

RUTAS = [
    '/api/posts/',
    '/api/tutors/',
    '/api/tutors/?text=programacion',
    '/api/posts/?text=programacion',
    '/api/subjects/',
]
UMBRAL_S = 2.0  # RNF-01


def una_peticion(url: str, timeout: float) -> tuple[float, int, int]:
    inicio = time.perf_counter()
    try:
        with urllib.request.urlopen(url, timeout=timeout) as r:
            cuerpo = r.read()
            return time.perf_counter() - inicio, r.status, len(cuerpo)
    except urllib.error.HTTPError as e:
        return time.perf_counter() - inicio, e.code, 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--base', default='https://api.129.213.100.174.sslip.io')
    ap.add_argument('--reps', type=int, default=20)
    ap.add_argument('--timeout', type=float, default=15.0)
    ap.add_argument('--json', action='store_true', help='Imprime JSON en vez de tabla')
    args = ap.parse_args()

    resultados = []
    for ruta in RUTAS:
        url = args.base.rstrip('/') + ruta
        tiempos, codigos, tamanos = [], [], []
        for _ in range(args.reps):
            try:
                t, code, size = una_peticion(url, args.timeout)
            except (urllib.error.URLError, TimeoutError, OSError) as e:
                t, code, size = args.timeout, f'ERROR: {e.__class__.__name__}', 0
            tiempos.append(t)
            codigos.append(code)
            tamanos.append(size)
        ok = [t for t, c in zip(tiempos, codigos) if c == 200]
        resultados.append({
            'ruta': ruta,
            'peticiones': args.reps,
            'codigos': sorted({str(c) for c in codigos}),
            'mediana_s': round(statistics.median(ok), 3) if ok else None,
            'maximo_s': round(max(ok), 3) if ok else None,
            'bytes': tamanos[0],
            'cumple_rnf01': bool(ok) and max(ok) < UMBRAL_S,
        })

    meta = {
        'fecha_utc': datetime.now(timezone.utc).isoformat(timespec='seconds'),
        'base': args.base,
        'maquina': platform.platform(),
        'umbral_s': UMBRAL_S,
    }
    if args.json:
        print(json.dumps({'meta': meta, 'resultados': resultados}, ensure_ascii=False, indent=2))
    else:
        print(f"Fecha UTC: {meta['fecha_utc']}  Base: {meta['base']}  Repeticiones: {args.reps}")
        print(f"{'Ruta':<34}{'Códigos':<12}{'Mediana (s)':>12}{'Máximo (s)':>12}{'Bytes':>9}  <2 s (máx)")
        for r in resultados:
            print(f"{r['ruta']:<34}{','.join(r['codigos']):<12}{str(r['mediana_s']):>12}"
                  f"{str(r['maximo_s']):>12}{r['bytes']:>9}  {'sí' if r['cumple_rnf01'] else 'NO'}")
    return 0


if __name__ == '__main__':
    sys.exit(main())
