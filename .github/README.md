# Automatización de GitHub

Flujo del repositorio: **rama de trabajo → PR a `production` → checks → merge commit → deploy** (Vercel para el frontend, VPS manual para la API).

## Workflows

| Workflow | Archivo | Disparador | Qué hace |
|---|---|---|---|
| CI | `workflows/ci.yml` | `push` / `pull_request` → `production` | Tests Django, migraciones, tests MCP, build React |
| Revisiones (etiquetas) | `workflows/thermo-review.yml` | `pull_request` → `production`, `mobile/ios`, `mobile/android` (incl. `labeled` / `unlabeled`) | Exige las tres etiquetas de revisión solo si el PR toca `backend/`, `frontend/`, `mobile/` o `mcp_server/` |
| CodeQL | `workflows/codeql.yml` | `push` / `pull_request` → `production`; cron lunes 06:00 UTC | Análisis estático python + JS/TS |
| Dependabot auto-merge | `workflows/dependabot-auto-merge.yml` | PR de Dependabot → `production` | Merge automático solo patch/minor tras pasar checks |
| Wiki sync | `workflows/wiki-sync.yml` | `push` → `production` en `docs/wiki/**`; `workflow_dispatch` | Copia `docs/wiki/` al wiki de GitHub |
| Release Drafter | `workflows/release-drafter.yml` | `push` → `production` | Borrador de release notes |
| Stale | `workflows/stale.yml` | Cron diario | Cierra issues/PR inactivos |

Dependabot (`.github/dependabot.yml`) abre PR mensuales agrupados por ecosistema hacia `production`.

## Checks recomendados como obligatorios en `production`

Marcar en **Settings → Branches → Branch protection** para PRs hacia `production`:

| Nombre exacto del check |
|---|
| `Backend (Django)` |
| `Frontend (React)` |
| `Revisiones (etiquetas)` |
| `analyze (python)` |
| `analyze (javascript-typescript)` |

Los nombres `analyze (…)` corresponden al job matrix del workflow **CodeQL**. Dependabot auto-merge respeta los mismos checks requeridos antes de mezclar.