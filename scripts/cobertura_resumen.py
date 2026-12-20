#!/usr/bin/env python3
"""Resume un reporte JSON de coverage.py por app Django (RNF-10: al menos 70 % de la lógica).

Uso (desde backend/):
  DB_ENGINE=sqlite .venv/bin/coverage run --branch --omit='*/migrations/*,*/test*.py,*/tests.py,*/__init__.py,manage.py' manage.py test
  .venv/bin/coverage json -o /tmp/cobertura-backend.json
  python3 ../scripts/cobertura_resumen.py /tmp/cobertura-backend.json

Agrupa los archivos por su primer directorio (accounts, tutoring, payments...). Solo usa la
biblioteca estándar. La cifra de líneas incluye código de configuración (config/) y de
administración; por eso se reporta también la cobertura sin config/ y sin mcp_oauth/.
"""
import json
import sys
from collections import defaultdict

META = 70.0  # RNF-10


def pct(cubiertas: int, total: int) -> float:
    return round(100.0 * cubiertas / total, 2) if total else 0.0


def main() -> int:
    if len(sys.argv) != 2:
        print(__doc__)
        return 2
    with open(sys.argv[1], encoding='utf-8') as f:
        data = json.load(f)

    por_app = defaultdict(lambda: [0, 0])  # app -> [cubiertas, total]
    for ruta, info in data['files'].items():
        partes = ruta.replace('\\', '/').split('/')
        if 'repo' in partes:  # rutas absolutas: desde la carpeta del repositorio
            partes = partes[partes.index('repo') + 1:]
        while partes and partes[0] in ('', '.', '..'):
            partes = partes[1:]
        app = partes[0] if len(partes) > 1 else '(raíz)'
        resumen = info['summary']
        por_app[app][0] += resumen['covered_lines']
        por_app[app][1] += resumen['num_statements']

    tot = data['totals']
    print(f"Total: {tot['covered_lines']} de {tot['num_statements']} líneas = {tot['percent_covered']:.2f} %"
          f"  (ramas: {tot.get('percent_covered_display', '')})")
    print(f"{'App':<16}{'Líneas cubiertas':>18}{'Líneas':>9}{'Cobertura':>12}")
    for app in sorted(por_app, key=lambda a: -por_app[a][1]):
        c, t = por_app[app]
        print(f"{app:<16}{c:>18}{t:>9}{pct(c, t):>11.2f}%")

    excluidas = ('config', 'mcp_oauth')
    c = sum(v[0] for a, v in por_app.items() if a not in excluidas)
    t = sum(v[1] for a, v in por_app.items() if a not in excluidas)
    print(f"Sin {' ni '.join(excluidas)}: {pct(c, t):.2f} %  (umbral RNF-10: {META:.0f} %, "
          f"{'cumple' if pct(c, t) >= META else 'no cumple'})")
    print(f"Total: {'cumple' if tot['percent_covered'] >= META else 'no cumple'} el umbral de {META:.0f} %.")
    return 0


if __name__ == '__main__':
    sys.exit(main())
