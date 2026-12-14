# Inteligencia Humana

Plataforma de tutorías entre estudiantes de la Universidad Nacional de Colombia. Cualquier persona con cuenta `@unal.edu.co` puede pedir una tutoría, y, si activa su perfil de tutor, también puede enseñar.

Proyecto de Ingeniería de Software II, semestre 2026-II. Docente: Eng. Liliana Marcela Olarte, M.Sc. Equipo G2 Reboco.

| Recurso | Enlace |
|---|---|
| Sitio en producción | https://inteligencia-humana-phi.vercel.app |
| Wiki (arquitectura, API, despliegue, pagos, seguridad) | https://github.com/its-camilo/Inteligencia-Humana/wiki |
| API en producción | https://api.129.213.100.174.sslip.io/api/ |
| Matriz de trazabilidad (HU, RF, RNF) | [docs/TRAZABILIDAD.md](docs/TRAZABILIDAD.md) |
| Evidencia de requisitos no funcionales | [docs/EVIDENCIA-RNF.md](docs/EVIDENCIA-RNF.md) |

Hay una cuenta de prueba para revisar la plataforma sin Google. Su correo y su clave no se publican en este repositorio. Pídelos al equipo.

## Equipo

| Integrante | Área (según [AGENTS.md](AGENTS.md)) |
|---|---|
| Camilo Alejandro Lagos Malaver | Backend: cuentas, pagos, IA, despliegue |
| Brahian Camilo Gomez Carvajal | Frontend: integración, admin, notificaciones, rutas y tipos compartidos |
| Oscar Javier Saavedra Montero | Frontend: reseñas, catálogo, documentación y pruebas E2E |
| Angel Palacio Suarez | UX/UI: estilos, diseño y animaciones |
| Sergio David Motta Romero | Mobile (Android e iOS) |

## Cómo funciona

Una sola cuenta sirve para aprender y, con el perfil de tutor aprobado, para enseñar. Hay tres caminos para llegar a una tutoría:

| Camino | Quién empieza | Qué pasa |
|---|---|---|
| Solicitud abierta | Estudiante publica lo que necesita | Los tutores se postulan y el estudiante elige uno. |
| Solicitud directa | Estudiante elige un tutor y una de sus franjas | El tutor acepta o rechaza. |
| Oferta | Tutor publica una clase con cupo | Los estudiantes toman un cupo. Si la clase está llena, entran a la lista de espera. |

En los tres caminos, antes de agendar se verifica que la persona no tenga otra tutoría a esa hora (BR-10).

Reglas vigentes:

- **Plazos:** se puede pedir, tomar un cupo o postularse hasta 30 minutos antes del inicio (`tutoring/limits.py`). Se puede cancelar hasta 15 minutos antes.
- **Sin cambio de horario:** una tutoría se cancela y, si se quiere, se pide otra. La función «Pedir otro horario» se retiró del producto. Su modelo y su historial quedan en la base de datos, sin endpoints ni botones.
- **Asistencia (HU-21, RF-34):** tutor y aprendiz confirman si asistió la otra persona. Tres inasistencias confirmadas en 30 días bloquean agendar tutorías nuevas hasta que pasen 30 días desde la más antigua. Lo ya agendado se mantiene.

## Funciones

### Cuentas y acceso

- Ingreso con Google, restringido al dominio `@unal.edu.co`.
- Ingreso con correo y contraseña (`ALLOW_EMAIL_LOGIN`). Está apagado en producción.
- Cuenta local de administración, que entra a `/admin` y al sitio de Django.
- Registro con consentimiento informado (Ley 1581 de 2012). El servidor guarda la fecha del consentimiento.
- Teléfono obligatorio al guardar el perfil. Lo ven las contrapartes de una tutoría confirmada y el equipo de reembolsos.
- Descarga de mis datos en JSON (`accounts/me/export/`).
- Favoritos de tutores y de clases.

### Búsqueda y catálogo

- Cartelera de publicaciones (`/cartelera`) y directorio de tutores (`/tutores`), con filtros por materia y día.
- Búsqueda de texto sin distinguir mayúsculas, sin tildes y sin importar el orden de las palabras (`config/search.py`).
- Materias administradas desde `/admin`. Una materia con uso no se puede borrar.

### Tutorías

- Solicitud abierta, solicitud directa y oferta con cupo, con lista de espera.
- Aceptar o rechazar solicitudes, con estados visibles en «Mis tutorías» (calendario e historial).
- Cancelación con las reglas de plazo y aviso a la otra parte.
- Cierre automático de tutorías (`close_sessions`) o confirmación de ambas partes antes de la hora de fin.
- Chat por tutoría. Oculta teléfonos, correos y números largos antes de guardar el mensaje. Se actualiza cada 5 segundos mientras la pestaña está visible.

### Pagos

- Tutorías gratuitas (precio $0) o pagas con Wompi (checkout web).
- Sin apartado de cupo: el cupo se confirma solo cuando Wompi aprueba el pago. Un pago rechazado no ocupa cupo.
- Webhook de Wompi verificado con firma SHA256 en tiempo constante. Un pago aprobado sin cupo disponible o con cruce de horario queda como «por devolver».
- Precio mínimo para tutorías pagas: $15.000 COP. Las publicaciones gratuitas siguen permitidas.
- Reparto 70/30: el tutor recibe el 70 % de lo cobrado, redondeado hacia abajo a pesos enteros (`payments/models.py`, `tutor_share`).
- **Reembolsos con decisión de la administración.** El sistema nunca devuelve dinero por su cuenta. La administración devuelve el pago por fuera (panel de Wompi o transferencia) y lo marca como devuelto. Marcar es definitivo: un pago devuelto no vuelve a aparecer como pendiente.
- **Pagos a tutores por Pagos a Terceros de Wompi.** Cuando la administración aprueba una solicitud de pago con sus evidencias, la plataforma dispersa el dinero al celular del tutor. Primero intenta Nequi y, si Wompi rechaza con seguridad, intenta Bre-B. Antes de cada envío guarda un intento y usa una clave de idempotencia, así que nunca envía dos veces. Si el envío queda incierto, no reintenta sino que pide revisar el panel de Wompi. Sin credenciales de Pagos a Terceros, el pago se envía a mano.
- Webhook de eventos de Pagos a Terceros (`payments/wompi/payouts/webhook/`), que confirma el estado final de cada dispersión.

Detalle de configuración y de cada regla: [docs/PAGOS-WOMPI.md](docs/PAGOS-WOMPI.md) y [docs/TUTORIAS-GRATUITAS.md](docs/TUTORIAS-GRATUITAS.md).

### Asistencia

- Confirmación de asistencia por tutor y aprendiz (`AttendanceBox`).
- Apelación de una marca de inasistencia. La administración la mantiene o la retira y deja registro en la auditoría.
- Bloqueo temporal por inasistencias repetidas (RF-34). No es un baneo de la cuenta.

### Calificaciones

- Calificación de 1 a 5 estrellas y comentario opcional, una vez por tutoría realizada.
- Promedio y reseñas en el perfil del tutor. Las reseñas ocultas no cuentan para el promedio.
- Moderación de reseñas desde `/admin`.

### Google Calendar

- Sincronización de las tutorías con Google Calendar, solo si el usuario la autoriza.
- Sincronización automática y botón «Resincronizar calendar» en «Mis tutorías». Resincronizar actualiza el evento existente y no lo duplica.

### Correos y notificaciones

- Avisos dentro de la app (`/avisos`) con contador que se actualiza cada 30 segundos.
- Correos por Gmail API desde un remitente del proyecto. Cubren solicitudes recibidas, cambios de estado, cancelaciones, recordatorios de 24 horas y de 1 hora, pagos a tutores y falta de opinión.
- Sin notificaciones push.

### Asistente de IA (`/asistente`)

- Recomienda tutores a partir de una necesidad escrita en lenguaje natural.
- Funciona con reglas por defecto. Dos etapas opcionales usan un modelo externo: `AI_API_KEY` (API compatible con OpenAI) interpreta la consulta, y `OPENROUTER_API_KEY` (OpenRouter) redacta la respuesta con RAG. Sin llaves, el asistente responde con reglas.
- Límite diario por cuenta (`AI_DAILY_LIMIT`).
- Los tutores que muestra siempre salen de la base de datos.

### Administración (`/admin`)

- Cuentas: buscar, activar y desactivar. Desactivar bloquea el acceso.
- Aprobar o rechazar perfiles de tutor.
- Materias: crear, editar y borrar si no tienen uso.
- Reseñas: ocultar y restaurar.
- Pagos: reembolsos pendientes, solicitudes de pago a tutores y su estado con Wompi.
- Supervisión: línea de tiempo de publicaciones y tutorías, métricas y apelaciones de asistencia.
- Auditoría: cada acción administrativa queda con fecha y cuenta responsable (`AdminAuditLog`).

### Servidor MCP (solo lectura)

- Expone la plataforma a asistentes compatibles con Model Context Protocol en `/mcp`, con OAuth. Solo permite consultas.
- Detalle en [docs/MCP.md](docs/MCP.md).

### Seguridad

- HTTPS en todo el tráfico (Caddy en el VPS). Cookies seguras fuera de `DEBUG`.
- Contraseñas con hash de Django. Sesión de API con JWT: 30 minutos de acceso y 7 días de refresco.
- Límites por IP (DRF) en el ingreso de administración y en los webhooks de Wompi.
- Content Security Policy en `frontend/vercel.json`, con orígenes permitidos para la API, Google y el checkout de Wompi.
- CodeQL para Python y JavaScript/TypeScript, en cada cambio a `production` y cada semana.
- Secretos solo por variables de entorno. Política de reporte en [SECURITY.md](SECURITY.md).

## Historias de usuario

Las 21 historias del Workshop 1 (HU-01 a HU-21) están en `production`. La matriz completa, con rutas, código y pruebas de cada una, está en [docs/TRAZABILIDAD.md](docs/TRAZABILIDAD.md).

| HU | Historia | HU | Historia |
|---|---|---|---|
| HU-01 | Registro con consentimiento (Ley 1581) | HU-12 | Tutorías programadas y realizadas |
| HU-02 | Perfil | HU-13 | Cancelación de tutoría |
| HU-03 | Materias del tutor | HU-14 | Calificar una tutoría |
| HU-04 | Experiencia del tutor | HU-15 | Calificaciones y promedio del tutor |
| HU-05 | Disponibilidad | HU-16 | Moderación de reseñas |
| HU-06 | Búsqueda de tutores | HU-17 | Recomendación con IA |
| HU-07 | Perfil de tutor | HU-18 | Gestión de cuentas |
| HU-08 | Solicitud de tutoría | HU-19 | Gestión de materias |
| HU-09 | Aviso de solicitudes pendientes | HU-20 | Supervisión y auditoría |
| HU-10 | Aceptar o rechazar solicitudes | HU-21 | Confirmación de asistencia |
| HU-11 | Estado de mis solicitudes | | |

## Arquitectura y stack

```
Navegador / Vercel ──HTTPS──> Caddy ──> API Django (gunicorn) ──> PostgreSQL
  React + Vite                          │        └──> Redis (caché y límites)
                                        ├──> Google (OAuth, Calendar, Gmail API)
                                        ├──> Wompi (recaudo y Pagos a Terceros)
                                        └──> OpenRouter u otro modelo (opcional)
```

| Capa | Tecnología |
|---|---|
| Frontend | React 18.3, TypeScript, Vite 8, React Router 7, CSS Modules |
| Backend | Python 3.12, Django 5.2, Django REST Framework 3.18, SimpleJWT, gunicorn, WhiteNoise |
| Base de datos | PostgreSQL 16 en el VPS. Local: MySQL 8.4 en Docker o SQLite |
| Caché y límites | Redis 7 (`REDIS_URL`); en local, caché en memoria |
| Infraestructura | Docker Compose (api, db, redis, caddy) en un VPS arm64. Frontend en Vercel |
| Pruebas | `unittest` de Django, Node test runner, Playwright (E2E con Chromium) |
| Móvil | Expo SDK 54, React Native 0.81 (en desarrollo) |

### Apps del backend

| App | Responsabilidad |
|---|---|
| `accounts` | Cuentas, login, perfil, tutores, disponibilidad, exportación de datos, auditoría |
| `catalog` | Materias y categorías |
| `tutoring` | Publicaciones, solicitudes, tutorías, chat, cupos, lista de espera, asistencia, métricas |
| `payments` | Checkout de Wompi, reembolsos, solicitudes de pago a tutores y dispersiones |
| `reviews` | Calificaciones, reseñas y moderación |
| `notifications` | Avisos en la app, correos por Gmail API, recordatorios |
| `ai` | Asistente de recomendación (reglas y, opcionalmente, modelo externo) |
| `mcp_oauth` | OAuth del servidor MCP |
| `config` | Ajustes, errores de dominio, búsqueda, caché, paquete principal |

### Patrones de diseño y decisiones

- **Capa de servicios.** La lógica de negocio vive en `services.py` de cada app. Las vistas solo validan la entrada y responden.
- **Transacciones con bloqueo.** Los cupos, los horarios y las cuentas se revisan dentro de `transaction.atomic` con `select_for_update`. Así dos pagos o dos solicitudes simultáneas no pasan la misma validación.
- **Señales y efectos después del commit.** Los avisos y correos se disparan con señales de Django (`notifications/receivers.py`) y `transaction.on_commit`, así no salen para cambios que luego se revierten.
- **Adaptadores de integración.** Wompi, Gmail, Google, OpenRouter y el modelo de IA se acceden desde módulos propios (`payments/wompi.py`, `notifications/gmail.py`, `ai/openrouter.py`, `ai/llm.py`). Cambiarlos no toca la lógica de negocio.
- **Degradación controlada.** Sin credenciales, las funciones externas quedan apagadas o usan reglas. Por ejemplo, sin `WOMPI_*` el checkout responde 503 `PAYMENTS_DISABLED` y el asistente funciona sin modelo.
- **Idempotencia en pagos.** Cada dispersión a un tutor usa una clave derivada de la solicitud, y se guarda el intento antes de llamar a Wompi.
- **Webhooks firmados.** Los eventos de Wompi se aceptan solo si el checksum coincide, comparado en tiempo constante.
- **Puertos y adaptadores en el frontend.** `frontend/src/domain/ports.ts` define lo que necesita la interfaz. `infrastructure/` tiene dos adaptadores (HTTP contra Django y datos de ejemplo en memoria). `infrastructure/container.ts` elige uno según `VITE_API_URL`.
- **Capas del frontend.** `domain/` (reglas puras, con pruebas), `application/` (estado y casos de uso), `infrastructure/` (HTTP, Google, Calendar) y `ui/` (páginas y componentes).
- **Búsqueda portable.** La normalización sin tildes se aplica igual en Python y en la base de datos (Replace y Lower), así que funciona en SQLite, MySQL y PostgreSQL.

Modelo de datos y API: [wiki](https://github.com/its-camilo/Inteligencia-Humana/wiki) y [docs/API-TUTORIAS.md](docs/API-TUTORIAS.md).

## Estructura del repositorio

```
backend/          Django 5.2 + DRF. Apps: accounts, catalog, tutoring, payments, reviews,
                  notifications, ai, mcp_oauth, config. Despliegue en backend/deploy/
frontend/         React 18 + TypeScript + Vite. Ver frontend/README.md
mcp_server/       Servidor MCP de solo lectura. Ver docs/MCP.md
mobile/           App Expo (Android e iOS), en desarrollo. Ver mobile/README.md
scripts/          Mediciones de latencia, concurrencia, IA, cobertura y responsive
docs/             Guías de instalación, despliegue, administración, pagos, asistente, legales y evidencia
docs/wiki/        Fuente de la wiki del repositorio (se publica con el workflow wiki-sync)
Workshop-2/       Entrega de diseño (dominio, reglas, clases, modelo relacional)
Workshop_1_English.docx   Requisitos e historias de usuario
```

## Correrlo en local

La guía paso a paso para principiantes está en [docs/INSTALACION.md](docs/INSTALACION.md). Requisitos: Python 3.12 o superior, Node.js 20.19 o superior (o 22.12 o superior), y Docker si quieres MySQL. Sin Docker, usa SQLite.

### Backend

```bash
cd backend
docker compose up -d                                   # MySQL local (omitir con DB_ENGINE=sqlite)
python -m venv .venv && .venv/bin/pip install -r requirements.txt
cp .env.example .env                                   # ajusta los valores locales
.venv/bin/python manage.py migrate
.venv/bin/python manage.py seed_demo                  # datos de ejemplo
.venv/bin/python manage.py runserver                  # http://localhost:8000
```

### Frontend

```bash
cd frontend
npm install
echo "VITE_API_URL=http://localhost:8000/api" > .env.local
echo "VITE_EMAIL_LOGIN=true" >> .env.local
npm run dev                                           # http://localhost:5173
```

Sin `VITE_API_URL`, el frontend usa datos de ejemplo guardados en el navegador y no necesita backend.

### Pruebas

```bash
# Backend: suite de Django con SQLite
cd backend && DB_ENGINE=sqlite .venv/bin/python manage.py test
cd backend && .venv/bin/python manage.py makemigrations --check --dry-run   # no faltan migraciones
cd backend && python -m unittest discover -s ../mcp_server/tests -p 'test_*.py'   # servidor MCP (usa tu Python)

# Frontend: pruebas de dominio y compilación
cd frontend && npm test
cd frontend && npm run build

# E2E con Playwright (Chromium). Levanta su propia API en el puerto 8010 y el front en 4173,
# con una base SQLite temporal y datos de seed_demo. Nunca apunta a producción.
cd frontend && npx playwright install chromium        # solo la primera vez
cd frontend && npm run test:e2e
```

La suite E2E necesita `backend/.venv` con las dependencias del backend. Su guía está en [frontend/e2e/README.md](frontend/e2e/README.md).

## Variables de entorno

Esta tabla lista solo los nombres. Los valores van en `backend/.env` (local) o en el entorno del servicio (producción). Nunca van en el repositorio. Las plantillas están en `backend/.env.example`, `backend/.env.prod.example`, `frontend/.env.example` y `mobile/.env.example`.

### Backend

| Grupo | Variables |
|---|---|
| Django y red | `SECRET_KEY`, `DEBUG`, `ALLOWED_HOSTS`, `CORS_ALLOWED_ORIGINS`, `CSRF_TRUSTED_ORIGINS`, `APP_URL` |
| Base de datos | `DB_ENGINE`, `DATABASE_URL`, `DB_HOST`, `DB_PORT`, `DB_NAME`, `DB_USER`, `DB_PASSWORD`, `SQLITE_PATH` |
| Caché | `REDIS_URL` |
| Ingreso | `GOOGLE_CLIENT_ID`, `ALLOW_EMAIL_LOGIN`, `LOCAL_ADMIN_USERNAME`, `LOCAL_ADMIN_PASSWORD`, `ADMIN_LOGIN_RATE`, `DEMO_ACCOUNT_PASSWORD` |
| Correo (Gmail API) | `GMAIL_CLIENT_ID`, `GMAIL_CLIENT_SECRET`, `GMAIL_REFRESH_TOKEN`, `GMAIL_SENDER` |
| Pagos (Wompi, recaudo) | `WOMPI_ENV`, `WOMPI_PUBLIC_KEY`, `WOMPI_PRIVATE_KEY`, `WOMPI_EVENTS_SECRET`, `WOMPI_INTEGRITY_SECRET`, `WOMPI_REDIRECT_URL` |
| Pagos a tutores (Wompi, Pagos a Terceros) | `WOMPI_PAYOUTS_API_KEY`, `WOMPI_PAYOUTS_USER_PRINCIPAL_ID`, `WOMPI_PAYOUTS_ACCOUNT_ID`, `WOMPI_PAYOUTS_BASE_URL`, `WOMPI_PAYOUTS_EVENTS_SECRET`, `PAYOUT_EVIDENCE_ROOT` |
| Asistente de IA | `AI_API_KEY`, `AI_BASE_URL`, `AI_MODEL`, `AI_TIMEOUT_SECONDS`, `AI_DAILY_LIMIT`, `OPENROUTER_API_KEY`, `OPENROUTER_BASE_URL`, `OPENROUTER_MODEL`, `OPENROUTER_TIMEOUT_SECONDS` |
| MCP | `MCP_OAUTH_ISSUER`, `MCP_RESOURCE_URL` |
| Despliegue (VPS) | `API_DOMAIN`, `ACME_EMAIL`, `POSTGRES_PASSWORD`, `REDIS_PASSWORD`, `ALERT_EMAIL`, `ALERT_WEBHOOK_URL` |

### Frontend y móvil

| Proyecto | Variables |
|---|---|
| Frontend (Vite) | `VITE_API_URL`, `VITE_GOOGLE_CLIENT_ID`, `VITE_EMAIL_LOGIN` |
| Móvil (Expo) | `EXPO_PUBLIC_API_URL`, `EXPO_PUBLIC_GOOGLE_WEB_CLIENT_ID` |

## Despliegue

| Parte | Dónde | Cómo |
|---|---|---|
| Frontend | Vercel, desde la rama `production` | `frontend/vercel.json` define el build, la reescritura de rutas para React Router y la CSP. Root Directory: `frontend`. Variables: `VITE_API_URL`, `VITE_GOOGLE_CLIENT_ID`. |
| Backend (API) | VPS arm64 con Ubuntu, Docker Compose | `backend/docker-compose.prod.yml` levanta `api` (gunicorn), `db` (PostgreSQL 16), `redis` y `caddy` (HTTPS automático). Se actualiza a mano con `backend/deploy/upgrade-api.sh`. |
| Tareas programadas | systemd en el VPS | Timers `ih-*` para correos, pagos pendientes, cierre de tutorías, respaldos y monitoreo. |
| MCP | Mismo backend | Ruta `/mcp` con OAuth. |

Guía completa: [docs/DESPLIEGUE-VPS.md](docs/DESPLIEGUE-VPS.md). El archivo `render.yaml` describe el despliegue anterior en Render, que no es el de producción.

## Flujo de trabajo

Detalle en [CONTRIBUTING.md](CONTRIBUTING.md).

1. Actualiza `production`: `git fetch origin && git switch production && git pull`.
2. Crea tu rama: `git switch -c feature/<integrante>-<tema> production`.
3. Haz los commits en tu rama, nunca en `production`.
4. Abre un **pull request hacia `production`**.
5. Deben pasar los checks **Backend (Django)** y **Frontend (React)** del workflow CI, y CodeQL.
6. Si el PR toca `backend/`, `frontend/`, `mobile/` o `mcp_server/`, debe tener las etiquetas `thermo-review-ok`, `frontend-ui-review-ok` y `performance-review-ok`. El workflow `thermo-review.yml` las exige.
7. Tras la revisión humana, mezcla con **merge commit**.

Mapa de workflows: [.github/README.md](.github/README.md). Las reglas de propiedad de archivos por integrante están en [AGENTS.md](AGENTS.md).

## Evidencia

Las pruebas, la cobertura, la latencia y la concurrencia de esta sección se midieron el 14 de diciembre de 2026 contra `production` (commit `55e6c8a`). Los detalles, los métodos y los límites de cada cifra están en [docs/EVIDENCIA-RNF.md](docs/EVIDENCIA-RNF.md), que todavía tiene las cifras del 13 de diciembre.

### Pruebas

| Suite | Resultado | Notas |
|---|---|---|
| Backend (`manage.py test`, SQLite) | 1123 pruebas: 1122 pasan y 1 error | El error es preexistente en `mcp_oauth.test_mcp_streamable.test_mcp_tools_list_with_oauth_jwt` (`ValueError` dentro de httpx). |
| Frontend (`npm test`) | 240 pruebas, 240 pasan | Lógica de dominio, aplicación e infraestructura. |
| E2E (Playwright, Chromium) | 6 de 6 pasan | Portada, cartelera, búsqueda, perfil de tutor, publicar, tomar cupo y Mis tutorías. No es un check requerido en CI. |

### Cobertura

| Medición | Resultado | Meta |
|---|---|---|
| Backend, líneas (`coverage.py`, con ramas) | 89.23 % (7676 de 8353) | 70 % (RNF-10) |
| Backend, sin `config/` ni `mcp_oauth/` | 92.47 % | |
| Frontend, líneas (Node test runner) | 82.28 % | Solo cuenta los archivos con pruebas. Los `.tsx` no entran en el cálculo. |

El paquete `mcp_server/` tiene 34.69 % de cobertura porque sus pruebas corren aparte, con `unittest`.

### Latencia

Medida desde fuera del servidor, con 20 peticiones en serie por ruta (`scripts/medir_latencia.py`, 14 de diciembre de 2026, 18:58 UTC):

| Ruta | Mediana | Máximo |
|---|---|---|
| `/api/posts/` | 0.56 s | 0.69 s |
| `/api/tutors/` | 0.53 s | 0.67 s |
| `/api/tutors/?text=programacion` | 0.48 s | 0.58 s |
| `/api/posts/?text=programacion` | 0.51 s | 0.63 s |
| `/api/subjects/` | 0.48 s | 0.59 s |

La meta de RNF-01 (menos de 2 s) se cumple en estas peticiones en serie.

### Concurrencia (honesta)

Prueba ligera: 20 peticiones simultáneas a `/api/posts/` (`scripts/carga_ligera.py`). Las 20 respondieron 200, con mediana 5.32 s y máximo 5.35 s.

- Con 20 peticiones a la vez, la mediana es unas diez veces la de una petición sola. Eso no cumple la meta de RNF-01 bajo carga, y RNF-09 (crecimiento de la latencia por debajo del 20 %) no se cumple en esta prueba.
- RNF-02 (500 usuarios concurrentes) **no está demostrado**. La prueba es de 20 peticiones. No se midió una carga mayor.
- La prueba no revisa la configuración del servidor, así que no identifica la causa del tiempo de respuesta bajo carga.

### Inteligencia artificial

- Con sesión y solo reglas (local): mediana 0.087 s. Es la respuesta del asistente sin modelo externo.
- Con un modelo externo (OpenRouter u otro): **no medido**. RNF-13 (menos de 3 s) no se puede declarar cumplido todavía.

### Otros requisitos no funcionales

La accesibilidad responsive (320, 390, 768 y 1440 px) y el movimiento reducido se midieron el 13 de diciembre, en el informe de EVIDENCIA-RNF. Las pendientes, como el contraste WCAG AA y la usabilidad del flujo de tres pasos (RNF-06), siguen en [docs/EVIDENCIA-RNF.md](docs/EVIDENCIA-RNF.md) y [docs/TRAZABILIDAD.md](docs/TRAZABILIDAD.md).

## Documentación

| Documento | Contenido |
|---|---|
| [docs/INSTALACION.md](docs/INSTALACION.md) | Instalación local para principiantes |
| [docs/DESPLIEGUE-VPS.md](docs/DESPLIEGUE-VPS.md) | Despliegue del backend en VPS y del frontend en Vercel |
| [docs/ADMINISTRACION.md](docs/ADMINISTRACION.md) | Panel `/admin`, cuenta local y cuenta de prueba |
| [docs/PAGOS-WOMPI.md](docs/PAGOS-WOMPI.md) | Pagos, reembolsos, reparto y Pagos a Terceros |
| [docs/TUTORIAS-GRATUITAS.md](docs/TUTORIAS-GRATUITAS.md) | Tutorías sin cobro |
| [docs/ASISTENTE-IA.md](docs/ASISTENTE-IA.md) | Asistente y modelos opcionales |
| [docs/NOTIFICACIONES.md](docs/NOTIFICACIONES.md) | Correos, Gmail API y recordatorios |
| [docs/API-TUTORIAS.md](docs/API-TUTORIAS.md) | Referencia de la API |
| [docs/MCP.md](docs/MCP.md) | Servidor MCP de solo lectura |
| [docs/AYUDA.md](docs/AYUDA.md) | Ayuda para usuarios |
| [docs/legal/](docs/legal/) | Política de privacidad y términos y condiciones |
| [docs/TRAZABILIDAD.md](docs/TRAZABILIDAD.md) | HU, RF y RNF con rutas, código y pruebas |
| [docs/EVIDENCIA-RNF.md](docs/EVIDENCIA-RNF.md) | Mediciones y método |
| [REVISION-REPOSITORIO.md](REVISION-REPOSITORIO.md) | Decisiones y diferencias entre entregas |
| [SECURITY.md](SECURITY.md) | Cómo reportar vulnerabilidades |
