# Inteligencia Humana

Plataforma web (y luego móvil) de tutorías entre estudiantes de la Universidad Nacional de Colombia.
Proyecto de Ingeniería de Software II, semestre 2026-II. Docente: Eng. Liliana Marcela Olarte, M.Sc.

## Equipo

- Camilo Alejandro Lagos Malaver — Backend
- Oscar Javier Saavedra Montero — Frontend
- Angel Palacio Suarez — UX/UI
- Sergio David Motta Romero — Frontend / Mobile
- Brahian Camilo Gomez Carvajal — Frontend

## Cómo funciona

Una sola cuenta institucional (`@unal.edu.co`) sirve para aprender y, si se activa el perfil de tutor, para enseñar.
Hay tres formas de llegar a una tutoría:

| Camino | Quién empieza | Qué pasa | Historias |
|---|---|---|---|
| Solicitud abierta | Estudiante publica lo que necesita | Los tutores se postulan y el estudiante elige uno | HU-08, BR-06 a BR-09 |
| Solicitud directa | Estudiante elige un tutor y una de sus franjas | El tutor acepta o rechaza | HU-06 a HU-10 |
| Oferta | Tutor publica una clase con cupo | Los estudiantes toman un cupo al instante | Workshop 2 |

En los tres casos, antes de agendar se verifica que nadie tenga otra tutoría a esa hora (BR-10).

## Estructura

```
frontend/   React 18 + TypeScript + Vite. Ver frontend/README.md
backend/    Django 5 + Django REST Framework + MySQL 8 (monolito modular)
docs/       Instalación paso a paso (docs/INSTALACION.md)
Workshop-2/ Entrega de diseño (dominio, reglas, clases, modelo relacional)
Workshop_1_English.docx  Requisitos e historias de usuario
```

## Correrlo

Guía completa para principiantes en [docs/INSTALACION.md](docs/INSTALACION.md). Resumen:

```bash
cd backend && docker compose up -d && python -m venv .venv && .venv/bin/pip install -r requirements.txt
cp .env.example .env && .venv/bin/python manage.py migrate && .venv/bin/python manage.py seed_demo
.venv/bin/python manage.py runserver
```

```bash
cd frontend && npm install
echo "VITE_API_URL=http://localhost:8000/api" > .env.local && echo "VITE_EMAIL_LOGIN=true" >> .env.local
npm run dev
```

Sin backend, `npm run dev` funciona con datos de ejemplo en el navegador (es lo que se publica en GitHub Pages).

## Ramas y CI/CD

- Ramas (`production`, `main`, `develop`, `feature/<integrante>-<tema>`) y reglas de PR: [CONTRIBUTING.md](CONTRIBUTING.md).
- CI (`.github/workflows/ci.yml`): tests y migraciones del backend, build del frontend, en push y PR a `main`, `develop`, `production` y `feature/*`.
- CD (`.github/workflows/cd.yml`): deploy en Render al hacer push a `production`, si el secret `RENDER_DEPLOY_HOOK_URL` existe.

## Estado

Las filas indican la release de cada historia.

| Historia | Estado |
|---|---|
| HU-01 Registro (con consentimiento Ley 1581) | Hecho |
| HU-02 Perfil, HU-03 Materias, HU-04 Experiencia, HU-05 Disponibilidad | Hecho |
| HU-06 Búsqueda de tutores, HU-07 Perfil de tutor | Hecho |
| HU-08 Solicitud, HU-09 Aviso de pendientes, HU-10 Aceptar/rechazar | Hecho (aviso dentro de la app, sin push) |
| HU-11, HU-12 Estado y agenda | Hecho |
| HU-13 Cancelación (Release 2) | Hecho |
| HU-14 a HU-16 Reseñas (calificar tras una tutoría realizada, promedio real, moderación por administración) | Hecho |
| Centro de notificaciones dentro de la app (solicitudes, aceptaciones, cancelaciones, recordatorios) | Hecho |
| HU-17 IA, HU-18 a HU-20 Administración | Pendiente (se usa el admin de Django) |

Despliegue en un VPS arm64 con Docker, Postgres y Caddy (HTTPS): [docs/DESPLIEGUE-VPS.md](docs/DESPLIEGUE-VPS.md).

Servidor MCP (solo lectura, OAuth + `/mcp`): [docs/MCP.md](docs/MCP.md).

Decisiones y diferencias entre entregas: [REVISION-REPOSITORIO.md](REVISION-REPOSITORIO.md).
