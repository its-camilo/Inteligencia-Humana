# Cómo contribuir

Guía de ramas, revisiones y automatización del repositorio Inteligencia Humana.

## Flujo de trabajo

El flujo vigente es directo hacia `production`:

1. Actualizar `production` localmente: `git fetch origin && git switch production && git pull`.
2. Crear una rama de trabajo: `git switch -c feature/<integrante>-<tema> production`.
3. Hacer commits en esa rama (solo en tu rama; no commits directos en `production`).
4. Abrir un **pull request hacia `production`**.
5. Esperar que pasen los checks de CI y CodeQL, y que el PR tenga las etiquetas de revisión obligatorias (ver más abajo).
6. Tras revisión humana, **mezclar con merge commit** en GitHub.
7. **Despliegue:** el frontend se publica en Vercel desde la rama `production`; la API Django en el VPS se actualiza de forma manual según [docs/DESPLIEGUE-VPS.md](docs/DESPLIEGUE-VPS.md).

Las ramas `develop` y `main` ya no forman parte del flujo de integración. Los workflows antiguos de Render, GitHub Pages y `cd.yml` no se usan.

### Ramas de equipo (referencia)

| Rama | Uso |
|---|---|
| `production` | Versión desplegada (Vercel + VPS). Destino de los PR. |
| `feature/<integrante>-<tema>` | Trabajo diario de cada integrante. |
| `mobile/ios`, `mobile/android` | Líneas móviles; al integrar a producción aplican las mismas revisiones por etiquetas que en PR a `production`. |

Integrantes para el prefijo `feature/`: `camilo`, `sergio`, `brahian`, `angel`, `oscar`.  
Ejemplo: `feature/camilo-solicitudes-directas`.

## Reglas

- Los PR van a `production`. Solo se mezclan con CI en verde (jobs **Backend (Django)** y **Frontend (React)**).
- Si el PR modifica código bajo `backend/`, `frontend/`, `mobile/` o `mcp_server/`, el workflow **Revisiones (etiquetas)** exige estas etiquetas (PR a `production` o ramas móviles):
  - `thermo-review-ok` — skill thermo-nuclear-code-quality-review (ver `AGENTS.md`).
  - `frontend-ui-review-ok` — skill frontend-ui-engineering.
  - `performance-review-ok` — skill performance-optimization.
- No subir secretos ni artefactos locales: `.env`, keystores, `db.sqlite3`, `dist/`, `node_modules/`, `.venv/`.
- Si cambias modelos de Django, incluye la migración en el mismo PR.

## Integración continua

- **CI** (`.github/workflows/ci.yml`): en `push` y `pull_request` hacia `production`. Tests del backend con SQLite, comprobación de migraciones, tests del servidor MCP y build del frontend.
- **CodeQL** (`.github/workflows/codeql.yml`): análisis de seguridad en `production` y cron semanal.
- **Dependabot** abre PR hacia `production`; el auto-merge solo aplica a actualizaciones *patch* y *minor* cuando los checks requeridos pasan.

Mapa completo de workflows: [.github/README.md](.github/README.md).

## Protección de ramas (recomendado)

En GitHub → Settings → Branches, para `production`:

- Exigir pull request antes de mezclar.
- Exigir los checks listados en [.github/README.md](.github/README.md) (CI, CodeQL, Revisiones por etiquetas cuando aplique).
- No permitir push directo.
- Usar **merge commit** como método de merge (no squash como flujo principal del equipo).