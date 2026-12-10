# Cómo contribuir

Guía de ramas y revisiones del repositorio Inteligencia Humana.

## Ramas

| Rama | Para qué sirve | Sale de | Se integra en |
|---|---|---|---|
| `production` | Versión estable. Es lo que está desplegado en Render. | — | — |
| `main` | Código revisado, listo para pasar a producción. | — | `production` |
| `develop` | Integración de todo el trabajo del equipo. | `main` | `main` |
| `feature/<integrante>-<tema>` | Trabajo de una persona en una funcionalidad. | `develop` | `develop` |
| `mobile/ios` | Trabajo de la app iOS. | `develop` | `develop` |
| `mobile/android` | Trabajo de la app Android. | `develop` | `develop` |

Integrantes para el nombre de las ramas `feature/`: `camilo`, `sergio`, `brahian`, `angel`, `oscar`.
Ejemplo: `feature/camilo-solicitudes-directas`.

El flujo normal:

1. Crear la rama desde `develop` actualizado: `git switch -c feature/<integrante>-<tema> develop`.
2. Trabajar y hacer commits en esa rama.
3. Abrir un PR hacia `develop`.
4. Cuando CI esté en verde y el PR esté revisado, hacer el merge a `develop`.
5. Para publicar, abrir un PR de `develop` a `main` y luego de `main` a `production`.

## Reglas

- Todo PR va a `develop`. Solo se mezcla con CI en verde (jobs **Backend (Django)** y **Frontend (React)**).
- Un merge a `production` sale solo de `develop` o de `main`. Ninguna otra rama se mezcla ahí.
- Los commits directos solo se hacen en tu propia rama `feature/`. No se hacen commits directos en `develop`, `main` ni `production`.
- No subir secretos ni artefactos locales: `.env`, keystores, `db.sqlite3`, `dist/`, `node_modules/`, `.venv/`. El `.gitignore` los excluye, pero revisa el diff antes de hacer commit.
- Si un cambio modifica modelos de Django, incluye la migración generada en el mismo PR.

## Integración continua y despliegue

- **CI** (`.github/workflows/ci.yml`) corre en push y PR hacia `main`, `develop`, `production` y `feature/*`. Ejecuta los tests del backend con SQLite, comprueba que no faltan migraciones y compila el frontend.
- **CD** (`.github/workflows/cd.yml`) despliega en Render cuando hay push a `production`, o manualmente desde `production`. Solo corre si CI pasa. Requiere el secret `RENDER_DEPLOY_HOOK_URL` en GitHub (Settings → Secrets and variables → Actions). Sin ese secret, el workflow termina bien y omite el deploy.

## Protección de ramas (recomendado)

En GitHub, Settings → Branches, para `develop`, `main` y `production`:

- Exigir Pull Request antes de mezclar.
- Exigir que pasen los checks `Backend (Django)` y `Frontend (React)`.
- Para `production`, no permitir push directo.
