# Matriz de trazabilidad

Estado verificado contra el código de `production` (base 3984aef) el 2026-12-13.

**Fuente de los requisitos:** `Workshop_1_English.docx`, secciones 5 a 7. En el README y en
este documento, **HU-xx** es la historia **US-xx** del Workshop 1, **RF-xx** es **FR-xx** y **RNF-xx**
es **NFR-xx**. La numeración coincide; solo cambia el prefijo.

**Estados usados**

- **En producción:** implementado y desplegado en `production`.
- **Parcial:** existe una parte del requisito. La diferencia se describe en la fila.
- **No implementado:** el requisito no está en el código.
- **No medido:** no hay evidencia de cumplimiento. Ver [EVIDENCIA-RNF.md](EVIDENCIA-RNF.md).

Las rutas de API están relativas a `/api/`. Las rutas de la app son las de `frontend/src/App.tsx`.
Las pruebas listadas son archivos del repo; cada archivo de `backend/<app>/` se corre con
`DB_ENGINE=sqlite .venv/bin/python manage.py test`.

## 1. Historias de usuario (HU-01 a HU-21)

| HU | Nombre | Estado | Dónde vive (ruta y código) | Pruebas que la cubren |
|---|---|---|---|---|
| HU-01 | Registro de cuenta con rol y consentimiento (Ley 1581) | En producción | `/registro`; `POST accounts/register/` → `accounts/views.py` (`Register`), consentimiento en `accounts/models.py` (`data_consent_at`) | `accounts/tests.py`, `accounts/test_local_admin.py` |
| HU-02 | Ver y editar perfil | En producción | `/perfil`; `accounts/me/` → `accounts/views.py` (`Me`) | `accounts/test_profile_fields.py` |
| HU-03 | Registrar materias que enseña el tutor | En producción | `/perfil` (sección tutor); `accounts/me/tutor-profile/` (`subject_ids`); catálogo en `catalog/` | `accounts/test_tutor_approval.py`, `accounts/test_profile_fields.py`, `catalog/test_admin_subjects.py` |
| HU-04 | Registrar experiencia del tutor | En producción | `/perfil`; `accounts/me/tutor-profile/` (`bio`) | `accounts/test_profile_fields.py` |
| HU-05 | Definir disponibilidad semanal del tutor | En producción | `/perfil`; `accounts/availability.py`, `accounts/me/tutor-profile/` (`availability`) | `accounts/test_weekly_availability.py`, `accounts/test_availability_days.py`, `accounts/test_weekly_migration.py`; frontend `domain/availability.test.ts`, `domain/weekdaySlots.test.ts` |
| HU-06 | Buscar tutores por materia y horario | En producción | `/tutores`; `GET tutors/` (`text`, `subject_id`, `weekday`) → `accounts/views.py` (`TutorSearch`), búsqueda tolerante en `config/search.py` | `config/test_search.py`, `tutoring/test_query_budget.py`, `tutoring/test_pagination.py` |
| HU-07 | Ver perfil público del tutor | En producción | `/tutores/:id`; `GET accounts/<id>/` (`PublicAccount`) | `accounts/test_tutor_approval.py`, `accounts/test_profile_fields.py`, `reviews/tests.py` |
| HU-08 | Pedir una tutoría | En producción | Directa: `/tutores/:id`, `POST tutors/<id>/requests/`. Abierta: `/publicar`, `POST posts/`. Lógica en `tutoring/services.py` | `tutoring/tests.py`, `tutoring/test_limits_and_rejected_offers.py`, `tutoring/test_apply_deadline.py` |
| HU-09 | Aviso de solicitudes pendientes al tutor | En producción (dentro de la app y por correo; sin notificaciones push) | `/avisos`; `notifications/receivers.py` → `notifications/inbox.py` (avisos) y `notifications/services.py` (correo por Gmail) | `notifications/test_inbox.py`, `notifications/tests.py`, `notifications/test_email_html.py` |
| HU-10 | Aceptar o rechazar solicitudes | En producción | `/mis-tutorias`; `posts/<id>/answer/`, `responses/<id>/accept/` | `tutoring/tests.py`, `tutoring/test_expired_answers.py`, `tutoring/test_account_locks.py` |
| HU-11 | Ver el estado de mis solicitudes | En producción | `/mis-tutorias`; `responses/mine/`, `sessions/mine/` | `tutoring/test_session_lifecycle.py`, `tutoring/tests.py` |
| HU-12 | Ver tutorías programadas y realizadas | En producción | `/mis-tutorias` (calendario e historial); `sessions/<id>/timeline/`, `tutoring/timeline.py`, `tutoring/user_timeline.py` | `tutoring/test_timeline.py`, `tutoring/test_user_timeline.py` |
| HU-13 | Cancelar una tutoría confirmada | En producción (cancelación hasta 15 min antes del inicio) | `sessions/<id>/cancel/`, `posts/<id>/cancel/`; regla en `tutoring/limits.py` y `tutoring/services.py` | `tutoring/test_cancel_rules.py`, `tutoring/test_cancel_deadline.py`, `tutoring/test_session_lifecycle.py` |
| HU-14 | Calificar una tutoría realizada | En producción | `sessions/<id>/review/` → `reviews/views.py` (`SessionReview`), `reviews/services.py`; una reseña por tutoría (restricción en `reviews/models.py`) | `reviews/tests.py`, `reviews/test_hidden_counts.py` |
| HU-15 | Ver calificaciones y promedio del tutor | En producción | `tutors/<id>/reviews/` → `reviews/views.py` (`TutorReviews`), `reviews/stats.py`; `frontend/src/ui/components/TutorReviewsList.tsx` | `reviews/test_hidden_counts.py`, `tutoring/test_reputation.py`; frontend `domain/reputation.test.ts` |
| HU-16 | Moderar reseñas | En producción | Panel `/admin`; `admin/reviews/`, `admin/reviews/<id>/hide/` y `restore/` | `reviews/tests.py`, `reviews/test_hidden_counts.py` |
| HU-17 | Recomendación de tutores con IA (lenguaje natural) | En producción. Con reglas por defecto; el modelo (OpenRouter o compatible) solo si hay llave en el entorno | `/asistente`; `ai/search/`, `ai/recommendations/`, `assistant/message/` → `ai/views.py`, `ai/rag.py`, `ai/assistant/`, `ai/openrouter.py` | `ai/tests.py`, `ai/test_assistant.py`; frontend `domain/assistantChat.test.ts`, `infrastructure/mock/assistantPlanner.test.ts` |
| HU-18 | Gestionar cuentas (buscar, activar y desactivar) | En producción, en `/admin` | `/admin`; `admin/accounts/`, `admin/accounts/<id>/active/` → `accounts/admin_views.py` | `accounts/test_admin_accounts.py`, `accounts/test_local_admin.py` |
| HU-19 | Gestionar materias (crear, editar, borrar si no tienen uso) | En producción, en `/admin` | `/admin`; `admin/subjects/` → `catalog/admin_views.py` | `catalog/test_admin_subjects.py`; frontend `domain/adminCatalog.test.ts` |
| HU-20 | Supervisar tutorías, reseñas y auditoría | En producción, en `/admin` | `/admin`; `admin/timeline/`, `admin/metrics/`, `admin/audit/` → `tutoring/admin_views.py`, `tutoring/timeline.py`, `accounts/audit.py` | `tutoring/test_timeline.py`, `tutoring/test_metrics.py`, `accounts/test_local_admin.py`; frontend `ui/admin/chartMath.test.ts` |
| HU-21 | Confirmación de asistencia (incluye bloqueo RF-34) | En producción | `/mis-tutorias` (`AttendanceBox`); `sessions/<id>/attendance/`, `attendance/mine/` → `tutoring/attendance.py` | `tutoring/test_attendance.py`; frontend `domain/attendance.test.ts` |

## 2. Requisitos funcionales (RF-01 a RF-29 y RF-34)

| RF | Requisito (resumen fiel al Workshop 1) | Estado | Cómo se cumple (código y ruta) | Pruebas |
|---|---|---|---|---|
| RF-01 | Registrar una cuenta indicando rol estudiante o tutor | En producción | HU-01; `accounts/views.py` (`Register`) | `accounts/tests.py` |
| RF-02 | Iniciar sesión con credenciales | En producción | Google (`auth/google/`) con cuenta @unal.edu.co; correo (`auth/email/`); cuenta local de administración (`auth/admin/`) | `accounts/test_local_admin.py`, `accounts/tests.py` |
| RF-03 | Cerrar sesión | En producción (en el cliente) | `frontend/src/application/SessionContext.tsx` (`logout`) borra la sesión local. No hay endpoint de cierre en el servidor. | Sin prueba automatizada de backend |
| RF-04 | Ver mi perfil | En producción | `accounts/me/` (GET) | `accounts/test_profile_fields.py` |
| RF-05 | Editar mi perfil | En producción | `accounts/me/` (PATCH) | `accounts/test_profile_fields.py` |
| RF-06 | Registrar las materias que enseña el tutor | En producción | `accounts/me/tutor-profile/` (`subject_ids`) | `accounts/test_tutor_approval.py` |
| RF-07 | Registrar la experiencia del tutor | En producción | `accounts/me/tutor-profile/` (`bio`) | `accounts/test_profile_fields.py` |
| RF-08 | Registrar la disponibilidad para dar tutorías | En producción | `accounts/availability.py`, `accounts/me/tutor-profile/` (`availability`) | `accounts/test_weekly_availability.py`, `accounts/test_availability_days.py` |
| RF-09 | Modificar la disponibilidad | En producción | Mismo endpoint que RF-08 (PATCH) | `accounts/test_weekly_availability.py` |
| RF-10 | Buscar tutores por materia y/o horario | En producción | `GET tutors/` (`subject_id`, `weekday`, `text`) y `ai/recommendations/` (`date`, `part_of_day`) | `config/test_search.py`, `ai/tests.py` |
| RF-11 | Mostrar los tutores que cumplen la búsqueda | En producción | `/tutores` (lista paginada) | `tutoring/test_pagination.py`, `config/test_search.py` |
| RF-12 | Mostrar el perfil del tutor (materias, experiencia, disponibilidad y calificación) | En producción | `/tutores/:id`; `accounts/<id>/` con `rating_avg` y `rating_count` | `accounts/test_tutor_approval.py`, `reviews/tests.py` |
| RF-13 | Pedir una tutoría con fecha y hora dentro de la disponibilidad | En producción | Directa: `tutors/<id>/requests/`. Se valida contra la disponibilidad en `tutoring/services.py`. | `tutoring/tests.py`, `tutoring/test_limits_and_rejected_offers.py` |
| RF-14 | Avisar al tutor de las solicitudes pendientes | En producción | Aviso en `/avisos` (`REQUEST_RECEIVED`, `APPLICATION_RECEIVED`) y correo | `notifications/test_inbox.py` |
| RF-15 | Aceptar o rechazar una solicitud | En producción | `posts/<id>/answer/` (directa), `responses/<id>/accept/` (postulaciones) | `tutoring/test_expired_answers.py`, `tutoring/tests.py` |
| RF-16 | Actualizar el estado de la solicitud tras la respuesta | En producción | Estados en `tutoring/models.py`; transición en `tutoring/services.py` | `tutoring/tests.py`, `tutoring/test_session_lifecycle.py` |
| RF-17 | Ver el estado y horario de mis tutorías | En producción | `sessions/mine/`, `responses/mine/`, `/mis-tutorias` | `tutoring/test_user_timeline.py`, `tutoring/test_session_lifecycle.py` |
| RF-18 | Cancelar una tutoría confirmada | En producción | `sessions/<id>/cancel/`. Plazo: hasta 15 min antes del inicio (`tutoring/limits.py`). | `tutoring/test_cancel_rules.py`, `tutoring/test_cancel_deadline.py` |
| RF-19 | Actualizar el estado de la tutoría al cancelar o terminar | En producción | Cancelación en `tutoring/services.py`. Terminar: `tutoring/lifecycle.py` (la tutoría pasa a realizada al llegar a la hora de fin, o antes si las dos partes confirman). | `tutoring/test_session_lifecycle.py`, `tutoring/test_cancel_rules.py` |
| RF-20 | Avisar del estado al cancelar o terminar | Parcial | Al cancelar se avisa a la otra parte (`SESSION_CANCELLED`, `notifications/receivers.py`). Al terminar **no** hay aviso propio: solo se pide la opinión cuando hay pago a tutor (`OPINION_REQUESTED`). | `notifications/test_inbox.py`, `notifications/tests.py` |
| RF-21 | Calificar una tutoría realizada | En producción | `sessions/<id>/review/` (1 a 5 estrellas) | `reviews/tests.py` |
| RF-22 | Escribir una reseña ligada a la tutoría y al tutor | En producción | `sessions/<id>/review/` (comentario opcional) | `reviews/tests.py` |
| RF-23 | Mostrar calificaciones y reseñas en el perfil del tutor | En producción | `tutors/<id>/reviews/`; `ui/components/TutorReviewsList.tsx` | `reviews/test_hidden_counts.py` |
| RF-24 | Calcular el promedio de calificaciones | En producción | `reviews/stats.py`; las reseñas ocultas no cuentan | `reviews/test_hidden_counts.py`, `tutoring/test_reputation.py` |
| RF-25 | Impedir más de una reseña por tutoría | En producción | Restricción única `one_review_per_session_reviewer` en `reviews/models.py` | `reviews/tests.py` |
| RF-26 | Moderar reseñas que incumplen las reglas | En producción | `admin/reviews/<id>/hide/` y `restore/` (panel `/admin`) | `reviews/tests.py` |
| RF-27 | Analizar la necesidad académica con IA (OpenRouter) | En producción, condicionado | `ai/rag.py` y `ai/openrouter.py` redactan con OpenRouter solo si `OPENROUTER_API_KEY` está definida. Sin llave, reglas (`ai/services.py`). | `ai/tests.py`, `ai/test_assistant.py` |
| RF-28 | Recomendar tutores relacionados con la necesidad | En producción | `ai/search/`, `ai/recommendations/`; el resultado sale siempre de la base de datos | `ai/tests.py` |
| RF-29 | Administrar las cuentas | En producción | `/admin`; `admin/accounts/`, `admin/accounts/<id>/active/` (desactivar bloquea el acceso) | `accounts/test_admin_accounts.py` |
| RF-34 | Bloquear agendar cuando hay inasistencias repetidas | En producción (bloqueo temporal de agendar; no es baneo de la cuenta) | `tutoring/attendance.py`: 3 inasistencias en 30 días impiden publicar, postularse, tomar cupos, pedir o aceptar tutorías hasta que pasen 30 días desde la más antigua. Lo ya agendado se mantiene y se puede cancelar. | `tutoring/test_attendance.py`; frontend `domain/attendance.test.ts` |

**Requisitos del Workshop 1 que no están en la lista anterior:** RF-30 a RF-33 (administración
de materias, tutorías, reseñas y auditoría: HU-19, HU-20), RF-35 y RF-36 (varias solicitudes en el
mismo horario y al mismo tutor: `tutoring/services.py`, código `SCHEDULE_CONFLICT`, pruebas `tutoring/tests.py`)
y RNF-13 (IA en menos de 3 s, ver sección 3).

## 3. Requisitos no funcionales (RNF-01 a RNF-12)

Las cifras vienen de [EVIDENCIA-RNF.md](EVIDENCIA-RNF.md), medidas el 2026-12-13.

| RNF | Requisito | Estado | Cómo se cumple y evidencia |
|---|---|---|---|
| RNF-01 | Búsqueda de tutores en menos de 2 s | Medido: cumple en secuencial | Producción, 20 peticiones por ruta: mediana de 0.45 a 0.53 s, máximo 0.67 s. Bajo 20 peticiones simultáneas la mediana sube a 4.15 s (ver RNF-02). |
| RNF-02 | Soportar 500 usuarios concurrentes | No demostrado; no cumple en la prueba | Prueba ligera de 20 peticiones simultáneas a `/api/posts/`: 20 de 20 respuestas 200, mediana 4.15 s, máximo 4.28 s. No se probó 500. |
| RNF-03 | HTTPS en todo el tráfico y contraseñas cifradas | En producción (HTTPS); contraseñas con hash | La API y el sitio van por HTTPS (Caddy, [DESPLIEGUE-VPS.md](DESPLIEGUE-VPS.md)). El ingreso normal es con Google y no guarda contraseña. La cuenta local de administración guarda la contraseña con `set_password` (hash de Django). |
| RNF-04 | Cumplir Habeas Data (Ley 1581 de 2012) | Parcial | Política de tratamiento en `docs/legal/politica-de-privacidad.md`. No hay revisión jurídica externa. |
| RNF-05 | Pedir consentimiento informado en el registro | En producción | Casilla de autorización en el registro; el servidor guarda `data_consent_at` (`accounts/views.py`). Prueba: `accounts/tests.py`. |
| RNF-06 | Pedir una tutoría en 3 pasos desde el perfil del tutor | No medido | Sin prueba de usabilidad. El flujo directo es `/tutores/:id` → elegir franja → enviar. |
| RNF-07 | Disponibilidad mínima garantizada en web y móvil | No medido | No hay monitoreo de disponibilidad ni medición de uptime. |
| RNF-08 | Sincronizar la solicitud entre web y móvil en 5 s | No medido; móvil incompleto | La app Expo está en `mobile/` y no se midió la sincronización. |
| RNF-09 | Crecer en usuarios sin que el tiempo de respuesta empeore más de 20 % | No demostrado; la prueba de carga ligera lo contradice | En serie la mediana es 0.53 s; con 20 simultáneas, 4.15 s (unas ocho veces más). |
| RNF-10 | Backend modular por apps Django y al menos 70 % de cobertura de la lógica | Medido: cumple en backend (ver EVIDENCIA) | Ocho apps Django (`accounts`, `catalog`, `tutoring`, `payments`, `reviews`, `notifications`, `ai`, `mcp_oauth`) más el paquete de configuración `config/`. Cobertura del backend medida en EVIDENCIA-RNF.md. |
| RNF-11 | No perder solicitudes ni tutorías confirmadas ante fallas temporales | Parcial | Datos en PostgreSQL (producción) con transacciones (`tutoring/services.py`). No hay prueba de caída del servidor. |
| RNF-12 | Registrar cada acción administrativa con fecha y responsable | En producción | `accounts/audit.py` guarda `AdminAuditLog` (fecha y cuenta). Se ve en `admin/audit/`. Pruebas: `accounts/test_local_admin.py`, `accounts/test_tutor_approval.py`. |

## 4. Alcance real: lo entregado fuera del alcance inicial

El Workshop 1 excluía pagos, chat, calendarios, mensajería y otras funciones. El producto las
incluye. Esta sección lista lo que existe en `production`.

| Función | Dónde vive | Notas |
|---|---|---|
| Pagos en línea con Wompi | `backend/payments/` (`wompi.py`, `services.py`, `views.py`); `/pago/resultado` | El cupo no se aparta: se confirma cuando Wompi aprueba el pago. Ver `docs/PAGOS-WOMPI.md`. |
| Tutorías gratuitas | Precio 0 en `tutoring/limits.py`; sin paso por Wompi | Ver `docs/TUTORIAS-GRATUITAS.md`. |
| Reembolsos manuales | `payments/views.py` (`AdminRefunds`, `AdminRefundMarkDone`) | La administración devuelve el pago por fuera y lo marca desde `/admin`, una sola vez. El sistema no devuelve dinero por su cuenta. |
| Pagos manuales a tutores | `payments/payouts.py`, `payments/payout_views.py` | El tutor pide el pago tras la tutoría; la administración aprueba y registra la transferencia manual con referencia. |
| Validación de tutores | `accounts/admin_views.py` (`TutorApprove`, `TutorReject`) | El perfil de tutor se aprueba antes de enseñar. |
| Chat de la tutoría | `tutoring/chat.py`, `tutoring/views.py` (`SessionMessages`) | Oculta teléfonos, correos y números largos. |
| Lista de espera | `tutoring/views.py` (`OfferWaitlist`, `MyWaitlist`) | Entra quien espera un cupo de una clase llena. |
| Favoritos (tutores y clases) | `accounts/views.py` (`FavoriteTutorToggle`), `tutoring/views.py` (`FavoriteOffers`) | Ver `frontend/src/ui/pages/FavoritesPage.tsx`. |
| Google Calendar | `frontend/src/infrastructure/google/`, `frontend/src/ui/components/CalendarAutoSync.tsx` | Solo si el usuario lo autoriza. |
| Correo por Gmail API | `backend/notifications/gmail.py`, `send_due_notifications` | Remitente dedicado del proyecto. |
| Métricas de administración | `tutoring/metrics.py`, `admin/metrics/` | Visible en `/admin`. |
| Trazabilidad administrativa | `admin/timeline/`, `admin/timeline/posts/` | Línea de tiempo de publicaciones y tutorías. |
| Servidor MCP de solo lectura | `backend/mcp_oauth/`; [MCP.md](MCP.md) | Con OAuth. |
| Asistente con reglas y RAG | `backend/ai/assistant/`, `ai/rag.py` | Ver `docs/ASISTENTE-IA.md`. |
| Reprogramación (**retirada**) | El modelo `RescheduleProposal` y su historial quedan en la base de datos. No hay endpoints ni botones. | No es función vigente. Los textos públicos ya no la mencionan (ver `docs/AYUDA.md`). |
