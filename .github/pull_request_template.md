## Qué cambia y por qué

<!-- Resumen breve. Enlaza la historia de usuario (HU-XX) si aplica. -->

## Cómo probar

<!-- Pasos concretos para revisar el cambio en local. -->

## Checklist

- [ ] El PR apunta a `production` (ver [CONTRIBUTING.md](../CONTRIBUTING.md)).
- [ ] CI en verde: **Backend (Django)** y **Frontend (React)**.
- [ ] Etiquetas de revisión si el cambio va a producción o ramas móviles: `thermo-review-ok`, `frontend-ui-review-ok`, `performance-review-ok`.
- [ ] Si cambian modelos, la migración va incluida.
- [ ] El diff no incluye `.env`, keystores, `db.sqlite3`, `dist/` ni `node_modules/`.
- [ ] Probado en local.