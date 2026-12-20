#!/usr/bin/env python3
"""Prueba de concurrencia ligera sobre un GET público (referencia para RNF-02).

Lanza N peticiones a la vez (un hilo por petición, arrancan con una barrera) y reporta errores,
códigos HTTP y latencia (mediana, p95 y máximo). Es una sola corrida. Por respeto al servicio
en producción, el valor máximo está acotado a 20 peticiones simultáneas.

Uso:
  python3 scripts/carga_ligera.py [--url URL] [--n 20]

Esto no demuestra 500 usuarios concurrentes (RNF-02): solo muestra cómo responde el servicio
ante un pico pequeño. Solo usa la biblioteca estándar.
"""
import argparse
import json
import statistics
import sys
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone

MAX_N = 20


def peticion(url: str, barrera: threading.Barrier, timeout: float) -> tuple[float, object]:
    barrera.wait()
    inicio = time.perf_counter()
    try:
        with urllib.request.urlopen(url, timeout=timeout) as r:
            r.read()
            return time.perf_counter() - inicio, r.status
    except urllib.error.HTTPError as e:
        return time.perf_counter() - inicio, e.code
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        return time.perf_counter() - inicio, f'ERROR: {e.__class__.__name__}'


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--url', default='https://api.129.213.100.174.sslip.io/api/posts/')
    ap.add_argument('--n', type=int, default=MAX_N)
    ap.add_argument('--timeout', type=float, default=20.0)
    args = ap.parse_args()
    n = min(args.n, MAX_N)

    barrera = threading.Barrier(n)
    salida = [None] * n

    def worker(i: int) -> None:
        salida[i] = peticion(args.url, barrera, args.timeout)

    hilos = [threading.Thread(target=worker, args=(i,)) for i in range(n)]
    inicio = time.perf_counter()
    for h in hilos:
        h.start()
    for h in hilos:
        h.join()
    duracion_total = time.perf_counter() - inicio

    tiempos = [t for t, _ in salida]
    codigos = [str(c) for _, c in salida]
    ok = [t for t, c in salida if c == 200]
    p95 = sorted(tiempos)[max(0, int(round(0.95 * n)) - 1)]
    resumen = {
        'fecha_utc': datetime.now(timezone.utc).isoformat(timespec='seconds'),
        'url': args.url,
        'peticiones_simultaneas': n,
        'respuestas_200': len(ok),
        'errores': n - len(ok),
        'codigos': {c: codigos.count(c) for c in sorted(set(codigos))},
        'mediana_s': round(statistics.median(tiempos), 3),
        'p95_s': round(p95, 3),
        'maximo_s': round(max(tiempos), 3),
        'duracion_total_s': round(duracion_total, 3),
    }
    print(json.dumps(resumen, ensure_ascii=False, indent=2))
    return 0 if resumen['errores'] == 0 else 1


if __name__ == '__main__':
    sys.exit(main())
