#!/usr/bin/env python3
"""Mide la latencia de la búsqueda con IA (RNF-13: respuesta en menos de 3 s).

Uso:
  python3 scripts/medir_ia.py [--base URL] [--reps N]
  IH_TOKEN=<JWT de una cuenta de prueba> python3 scripts/medir_ia.py   # medición autenticada

Sin IH_TOKEN, las rutas de IA exigen sesión (IsAuthenticated): el servidor responde 401 sin
buscar nada. Esa medición NO es la latencia de la IA; por eso el script lo marca como
`sin_sesion` y no calcula cumplimiento. Con IH_TOKEN mide POST /api/ai/search/ de verdad.
El token se lee del entorno y nunca se imprime ni se guarda.
"""
import argparse
import json
import os
import statistics
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone

CONSULTA = 'tutor de cálculo mañana en la tarde'
UMBRAL_S = 3.0  # RNF-13


def una(url: str, token: str | None, timeout: float) -> tuple[float, int]:
    cuerpo = json.dumps({'query': CONSULTA}).encode()
    cabeceras = {'Content-Type': 'application/json'}
    if token:
        cabeceras['Authorization'] = f'Bearer {token}'
    req = urllib.request.Request(url, data=cuerpo, headers=cabeceras, method='POST')
    inicio = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            r.read()
            return time.perf_counter() - inicio, r.status
    except urllib.error.HTTPError as e:
        return time.perf_counter() - inicio, e.code


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--base', default='https://api.129.213.100.174.sslip.io')
    ap.add_argument('--reps', type=int, default=10)
    ap.add_argument('--timeout', type=float, default=30.0)
    args = ap.parse_args()

    token = os.environ.get('IH_TOKEN') or None
    url = args.base.rstrip('/') + '/api/ai/search/'
    tiempos, codigos = [], []
    for _ in range(args.reps):
        try:
            t, code = una(url, token, args.timeout)
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            t, code = args.timeout, f'ERROR: {e.__class__.__name__}'
        tiempos.append(t)
        codigos.append(code)

    ok = [t for t, c in zip(tiempos, codigos) if c == 200]
    resumen = {
        'fecha_utc': datetime.now(timezone.utc).isoformat(timespec='seconds'),
        'url': url,
        'modo': 'autenticado' if token else 'sin_sesion',
        'peticiones': args.reps,
        'codigos': {str(c): codigos.count(c) for c in sorted(set(codigos), key=str)},
        'mediana_s': round(statistics.median(tiempos), 3),
        'maximo_s': round(max(tiempos), 3),
        'umbral_s': UMBRAL_S,
        'cumple_rnf13': (max(ok) < UMBRAL_S) if (token and ok and len(ok) == args.reps) else None,
    }
    print(json.dumps(resumen, ensure_ascii=False, indent=2))
    return 0


if __name__ == '__main__':
    sys.exit(main())
