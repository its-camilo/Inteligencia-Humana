# Despliegue

Inteligencia Humana se despliega en dos entornos: el frontend en **Vercel** y el backend en un **Oracle VPS** con contenedores **Podman** detrás de **Caddy**, con **PostgreSQL** como base de datos. Lo que se despliega es la rama `production` (ver [[Flujo de trabajo]]).

```text
Internet
   |
   +--> Vercel ............ Frontend React + TypeScript + Vite (SPA)
   |
   +--> Oracle VPS
          Caddy (HTTPS, proxy inverso)
            |
            v
          Podman: contenedor backend Django + DRF
            |
            v
          PostgreSQL
```

## Frontend: Vercel

- El frontend (React + TypeScript + Vite) se compila y se sirve desde **Vercel**.
- Vercel despliega a partir de la rama `production`; las ramas de trabajo generan despliegues de vista previa para revisión.
- La única configuración que el navegador necesita es la URL pública de la API (ver variables de entorno); ningún secreto vive en el frontend.

## Backend: Oracle VPS

- El backend (Django + Django REST Framework) corre en un **Oracle VPS**.
- Los servicios corren en contenedores **Podman**, de modo que el entorno de producción es reproducible y aislado del sistema anfitrión.
- **Caddy** actúa como proxy inverso frente al backend: recibe el tráfico HTTPS, termina TLS y reenvía las peticiones al contenedor de Django. Caddy también es el punto de entrada público del webhook de Wompi (ver [[Pagos Wompi]]).
- **PostgreSQL** almacena los datos de la plataforma (ver [[Modelo de datos]]); no se expone públicamente a Internet.

## Variables de entorno (solo nombres)

> En esta wiki se documentan **solo los nombres** de las variables, **nunca sus valores**. Los valores viven en Vercel (frontend) y en el Oracle VPS (backend), fuera del repositorio (ver [[Seguridad]]).

### Frontend (Vercel)

- `VITE_API_URL`

### Backend (Oracle VPS)

- `DJANGO_SECRET_KEY`
- `DJANGO_DEBUG`
- `DJANGO_ALLOWED_HOSTS`
- `DATABASE_URL`
- `POSTGRES_DB`
- `POSTGRES_USER`
- `POSTGRES_PASSWORD`
- `CORS_ALLOWED_ORIGINS`
- `CSRF_TRUSTED_ORIGINS`
- `OAUTH_UNAL_CLIENT_ID`
- `OAUTH_UNAL_CLIENT_SECRET`
- `WOMPI_PUBLIC_KEY`
- `WOMPI_PRIVATE_KEY`
- `WOMPI_EVENTS_SECRET`
- `WOMPI_INTEGRITY_SECRET`
- `OPENROUTER_API_KEY`
- `EMAIL_HOST_USER`
- `EMAIL_HOST_PASSWORD`
- `DEFAULT_FROM_EMAIL`

## Tareas programadas (*timers*)

Las tareas periódicas del backend se ejecutan con *timers* de systemd en el Oracle VPS, que lanzan los comandos de gestión de Django correspondientes. Entre ellas:

- **Recordatorios de tutorías:** envío por Gmail de los recordatorios de sesiones próximas (módulo `notifications`).
- **Conciliación de pagos:** revisión de pagos pendientes o sin confirmación final frente a Wompi (módulo `payments`, ver [[Pagos Wompi]]).
- **Mantenimiento:** tareas periódicas de limpieza y respaldo de la base de datos PostgreSQL.

## Servicios externos en producción

- **Wompi:** checkout, webhook y Pagos a Terceros. Ver [[Pagos Wompi]].
- **Gmail:** recordatorios por correo.
- **OpenRouter:** modelos del asistente IA basado en RAG.
- **OAuth UNAL:** autenticación institucional. Ver [[Seguridad]].

## Páginas relacionadas

- [[Home]] · [[Arquitectura]] · [[API]] · [[Modelo de datos]] · [[Flujo de trabajo]] · [[Pagos Wompi]] · [[Seguridad]]
