# Evidencia medida de requisitos no funcionales

Mediciones hechas el **2026-12-13** (UTC: entre 22:38 y 23:03). Cada cifra indica su fecha, su método y su límite.
Las metas vienen del Workshop 1 (`Workshop_1_English.docx`, sección 6). Los números que no aparecen aquí
no se han medido. Los scripts usados están en [`scripts/`](../scripts/).

Resumen:

| RNF | Meta | Resultado medido | Veredicto |
|---|---|---|---|
| RNF-01 búsqueda < 2 s | < 2 s | Producción, secuencial: máximo 0.674 s | Cumple en secuencial |
| RNF-02 500 usuarios concurrentes | 500 | 20 simultáneas: mediana 4.15 s | No demostrado; la prueba ligera no cumple 2 s |
| RNF-09 crecimiento ≤ 20 % de degradación | ≤ 20 % | Mediana 0.53 s en serie y 4.15 s con 20 simultáneas | No cumple en esta prueba |
| RNF-10 cobertura ≥ 70 % | ≥ 70 % | Backend 88.56 % (92.07 % sin `config/` ni `mcp_oauth/`); frontend 82.26 % de líneas en la lógica probada | Cumple |
| RNF-13 IA < 3 s | < 3 s | Sin credenciales en producción: solo se midió el 401. Local con reglas: mediana 0.087 s | No medido con modelo externo |
| RNF-06 pedir en 3 pasos, RNF-07 disponibilidad, RNF-08 sincronización web-móvil | Ver TRAZABILIDAD | Sin medición | No medido |

## 1. Latencia de búsqueda y listados (RNF-01)

- **Fecha:** 2026-12-13, 22:38 UTC.
- **Método:** `python3 scripts/medir_latencia.py --reps 20`. Veinte peticiones GET en secuencia por ruta. Tiempo total medido
  desde esta máquina (DNS, TLS, servidor y descarga). Sin concurrencia.
- **Base:** `https://api.129.213.100.174.sslip.io` (producción).
- **Meta:** menos de 2 s.

| Ruta | Código | Mediana (s) | Máximo (s) | Bytes | Cumple |
|---|---|---|---|---|---|
| `/api/posts/` | 200 | 0.526 | 0.674 | 24 246 | sí |
| `/api/tutors/` | 200 | 0.474 | 0.593 | 12 522 | sí |
| `/api/tutors/?text=programacion` | 200 | 0.472 | 0.613 | 1 882 | sí |
| `/api/posts/?text=programacion` | 200 | 0.477 | 0.598 | 1 363 | sí |
| `/api/subjects/` | 200 | 0.449 | 0.558 | 812 | sí |

La búsqueda de tutores usa el parámetro `text=`. Con `q=` el servidor ignora el filtro, por eso no se usó.

## 2. Concurrencia ligera (RNF-02, RNF-09)

- **Fecha:** 2026-12-13, 22:40 UTC.
- **Método:** `python3 scripts/carga_ligera.py --n 20`. Veinte hilos arrancan a la vez con una barrera, una sola corrida,
  GET `/api/posts/` en producción.
- **Resultado:** 20 de 20 respuestas 200, 0 errores. Mediana 4.153 s, p95 4.240 s, máximo 4.280 s, duración total 4.284 s.

Lectura: con 20 peticiones a la vez, la mediana es unas ocho veces la de una petición sola (0.526 s). El patrón es
compatible con que el servidor atienda casi una petición a la vez. Esta prueba no revisa la configuración del servidor
(número de procesos de gunicorn, conexiones a la base de datos) y no confirma la causa.
No se probó 500 usuarios concurrentes; la prueba es un pico pequeño de 20.

## 3. Cobertura de pruebas

### Backend (RNF-10, meta 70 %)

- **Fecha:** 2026-12-13, corrida final después de todos los cambios del backend.
- **Comandos:**
  - `DB_ENGINE=sqlite .venv/bin/python manage.py test` (prueba requerida).
  - `DB_ENGINE=sqlite .venv/bin/coverage run --branch --omit='*/migrations/*,*/test*.py,*/tests.py,*/__init__.py,manage.py,.venv/*' manage.py test`
    seguido de `coverage json` y `python3 scripts/cobertura_resumen.py <json>`. `coverage` se instaló en `backend/.venv` (paquete `coverage` 7.18.0).
- **Resultado de la prueba:** `Ran 941 tests`, 940 pasan y 1 error preexistente en
  `mcp_oauth.test_mcp_streamable.OAuthMcpStreamableTests.test_mcp_tools_list_with_oauth_jwt`
  (`ValueError: invalid literal for int() with base 10: ':1]'` dentro de httpx; no se tocó en este trabajo).

Cobertura de líneas con ramas (`--branch`):

| App | Líneas cubiertas | Líneas | Cobertura |
|---|---|---|---|
| tutoring | 1940 | 2066 | 93.90 % |
| ai | 1388 | 1498 | 92.66 % |
| payments | 1187 | 1233 | 96.27 % |
| accounts | 704 | 736 | 95.65 % |
| notifications | 666 | 706 | 94.33 % |
| mcp_oauth | 296 | 383 | 77.28 % |
| mcp_server (servidor MCP en la raíz) | 94 | 271 | 34.69 % |
| config | 226 | 234 | 96.58 % |
| reviews | 202 | 215 | 93.95 % |
| catalog | 158 | 160 | 98.75 % |
| **Total** | **6861** | **7502** | **88.56 %** |

- Sin `config/` ni `mcp_oauth/`: 92.07 %. Esta cifra incluye `mcp_server/`, que tiene 34.69 %.
- Las pruebas de `mcp_server/` no están en `manage.py test`; por eso su cobertura es baja. Se declara aquí y no se oculta.

### Frontend

- **Herramienta:** cobertura integrada de Node (`node --test --experimental-test-coverage`), Node v24.22.1.
- **Comando:** `npm test` (prueba requerida) y `node --test --experimental-test-coverage "src/**/*.test.ts"`.
- **Resultado de la prueba:** 190 tests, 190 pasan, 0 fallan.
- **Cobertura:** 82.26 % de líneas, 81.31 % de ramas, 76.67 % de funciones. **Limitación:** solo cuenta los archivos que cargan las pruebas
  (lógica de dominio, aplicación, infraestructura y utilidades de UI). Los componentes `.tsx` no se cargan y no entran en el cálculo.
  Por eso esta cifra no equivale a cobertura de la interfaz.

## 4. Inteligencia artificial (RNF-13, meta 3 s)

Las rutas de IA exigen sesión (`IsAuthenticated`). No hay credenciales de prueba en el repositorio ni en el entorno,
y no se crearon cuentas en producción. Por eso se midieron dos casos:

1. **Producción sin sesión** (`scripts/medir_ia.py`, 10 peticiones a `POST /api/ai/search/`, 2026-12-13 22:40 UTC):
   10 de 10 responden **401**, mediana 0.454 s, máximo 0.598 s. **Esto mide el rechazo de autenticación, no la IA.**
2. **Local con sesión, solo reglas** (SQLite local con `seed_demo`, token generado en local para una cuenta demo, servidor
   `runserver` en 127.0.0.1, sin `AI_API_KEY` ni `OPENROUTER_API_KEY`; 2026-12-13 22:40 UTC, 10 peticiones):
   10 de 10 responden **200**, mediana 0.087 s, máximo 0.336 s. Así responde el asistente cuando no hay modelo externo.

**No medido:** la latencia con el modelo externo (OpenRouter u otro proveedor). Para medirla hace falta una llave y una cuenta
de prueba. Con `IH_TOKEN=<JWT> python3 scripts/medir_ia.py --base <url>`, el script mide la ruta completa.
El número de RNF-13 no se puede declarar cumplido hasta tener esa medición.

## 5. Accesibilidad y diseño responsive (issue #26)

Medido con `scripts/verificar-responsive.mjs` sobre el build de producción (`npm run build`, `vite preview`), con datos de ejemplo
del front (sin backend) y Chromium headless. Anchos 320, 390, 768 y 1440 px; trece rutas (`/`, `/cartelera`, `/tutores`,
`/ingresar`, `/registro`, `/ayuda`, `/privacidad`, `/terminos`, `/asistente`, `/mis-tutorias`, `/perfil`, `/publicar`, `/admin`).
Las rutas protegidas redirigen a `/ingresar` sin sesión; el script anota la ruta final.

| Ancho | Filas con desborde horizontal | Elementos recortados por contenedor | Campos con font-size < 16 px | Objetivos < 44 px |
|---|---|---|---|---|
| 320 px | 0 | 0 | 0 | 0 |
| 390 px | 0 | 0 | 0 | 0 |
| 768 px | 0 | 0 | 0 | 94 en total (hasta 10 por ruta) |
| 1440 px | 0 | 0 | 0 | 94 en total (hasta 10 por ruta) |

- Antes de los cambios, la captura de inicio a 390 px mostraba el botón «Buscar» del hero cortado por el borde derecho,
  con `overflow: hidden` en `.hero`. El verificador de la primera corrida no lo marcó, por eso se añadió la detección de
  recortes. En la corrida inicial a 390 px había entre 4 y 11 objetivos menores de 44 px por ruta, por ejemplo «Ayuda» (41 × 21 px)
  y el botón «Ingresar» (91 × 36 px).
- Después de los cambios, 320 y 390 px quedan en 0 en todas las columnas.
- A 768 y 1440 px quedan objetivos menores de 44 px. En escritorio la meta de 44 px no aplica; a 768 px (tableta) sí aplica, y no se corrigió.
- Captura de inicio a 390 px sin desborde: `/tmp/resp-after/_.png` (no se versiona).

Contraste: los tokens (`--ink` sobre `--wall`, `--ink-soft` sobre papel y pared) se revisaron a ojo y el enfoque visible usa
el contorno de 3 px de `global.css`. **No se midió el contraste con una herramienta**, así que no se declara cumplimiento WCAG AA.

## 6. Animaciones y movimiento reducido (issue #23)

Medido con `scripts/verificar-movimiento.mjs` (Chromium headless, 390 px, `/cartelera` con datos de ejemplo):

| Modo de preferencia | Tarjetas `.rise` | Duración de la animación | Nombre de animación |
|---|---|---|---|
| sin preferencia | 9 | 0.32 s | `rise` |
| `prefers-reduced-motion: reduce` | 9 | 0.00001 s (regla global) | `none` en la tarjeta |

La transición de página (`rise`) sigue en el contenedor de la ruta; con la preferencia reducida su duración baja a 0.01 ms
por la regla global de `global.css`.

## Cómo repetir las mediciones

```bash
python3 scripts/medir_latencia.py --reps 20
python3 scripts/carga_ligera.py --n 20              # una sola corrida, máximo 20
python3 scripts/medir_ia.py --reps 10               # sin sesión: solo 401
IH_TOKEN=<JWT> python3 scripts/medir_ia.py          # con sesión de prueba
cd backend && DB_ENGINE=sqlite .venv/bin/coverage run --branch --omit='*/migrations/*,*/test*.py,*/tests.py,*/__init__.py,manage.py,.venv/*' manage.py test
cd backend && .venv/bin/coverage json -o /tmp/cobertura-backend.json && python3 ../scripts/cobertura_resumen.py /tmp/cobertura-backend.json
cd frontend && node --test --experimental-test-coverage "src/**/*.test.ts"
cd frontend && npm run build && npx vite preview --port 4173 &
PLAYWRIGHT_CORE=<ruta a playwright-core/index.mjs> CHROME_PATH=<chromium> node ../scripts/verificar-responsive.mjs --base http://localhost:4173
PLAYWRIGHT_CORE=<ruta a playwright-core/index.mjs> CHROME_PATH=<chromium> node ../scripts/verificar-movimiento.mjs --base http://localhost:4173
```

Los scripts de Playwright no añaden dependencias al proyecto: `PLAYWRIGHT_CORE` apunta a una instalación existente de `playwright-core`.
La medición de movimiento necesita el mismo binario de Chromium.
