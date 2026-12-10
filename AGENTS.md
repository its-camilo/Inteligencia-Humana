# AGENTS.md — Inteligencia Humana (G2 Reboco)

Guía para agentes de IA y para el equipo. Léela antes de tocar código.

## Proyecto
Plataforma de tutorías entre pares UNAL. Front React 18 + TypeScript + Vite;
backend Django 5.1 + DRF + JWT; PostgreSQL (Neon en producción, SQLite local);
Google OAuth @unal.edu.co; Google Calendar. Sustentación final: lunes 14 dic 2026.

## Ramas
- `production`: lo desplegado, estable. Solo recibe merges desde `develop`/`main`.
- `main`: código revisado.
- `develop`: integración. Todo entra por PR con CI verde.
- `feature/camilo`, `feature/sergio`, `feature/brahian`, `feature/angel`, `feature/oscar`: una por integrante, salen de `develop`.
- `mobile/ios` y `mobile/android`: salen de `develop` y vuelven a `develop`.

## Propiedad exclusiva de archivos (anti-choque)
- Camilo: `backend/accounts`, `backend/payments`, `backend/ai`, despliegue. Carga mayor: IA, Wompi, admin local, validación de tutores.
- Oscar: `backend/reviews`, `backend/catalog`, documentación, pruebas E2E.
- Brahian: `frontend/src/ui/pages/admin`, notificaciones, rutas y tipos compartidos (integrador del front).
- Angel: `frontend/src/ui/pages/history`, reseñas UI, `frontend/src/ui/styles`, animaciones. No toca rutas/tipos: los pide a Brahian.
- Sergio: `mobile/` (Android e iOS). No toca backend ni front web.

Cada app nueva de Django lleva sus propias migraciones. Nadie edita la zona de otro.
Orden de integración a `develop`: Oscar → Camilo → Brahian → Angel → Sergio.

## Reglas
- Comportamiento y textos existentes no cambian sin acuerdo del equipo.
- Sin secretos en el repo: nada de `.env`, keystores, tokens ni contraseñas.
- Backend: `DB_ENGINE=sqlite python manage.py test` debe pasar completo antes de PR.
- Frontend: `npm run build` sin errores antes de PR.
- Commits directos solo en tu rama; a `develop`/`production` solo por PR.
- No tocar migraciones ya aplicadas ni `.github/workflows` sin avisar a Camilo.

## Thermo-nuclear code quality review (obligatoria)
Antes de pasar código de `develop` a `production`, o de `develop` a `mobile/ios`/`mobile/android`, es obligatorio correr la skill thermo-nuclear-code-quality-review sobre el diff completo y corregir sus hallazgos de prioridad alta. Sin esa revisión registrada en el PR, el merge está prohibido. Además, antes de pasar de `develop` a `production` es obligatorio correr la skill frontend-ui-engineering (https://github.com/addyosmani/agent-skills/blob/main/skills/frontend-ui-engineering/SKILL.md) sobre la interfaz afectada: accesibilidad WCAG 2.1 AA, navegación por teclado, responsive 320/768/1024/1440, estados de carga/vacío/error/éxito y sistema de diseño del proyecto; corregir hallazgos de prioridad alta y registrar la corrida en el PR. También es obligatorio correr la skill performance-optimization (https://github.com/addyosmani/agent-skills/blob/main/skills/performance-optimization/SKILL.md): medir antes y después con datos reales (tiempos de API, tamaño de bundle, Core Web Vitals cuando aplique), no optimizar a ojo, y registrar las mediciones en el PR. El workflow `.github/workflows/thermo-review.yml` bloquea el PR si faltan las etiquetas `thermo-review-ok`, `frontend-ui-review-ok` o `performance-review-ok`.
