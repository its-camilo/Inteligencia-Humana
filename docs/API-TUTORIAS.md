# Tutorías: cierre, chat, favoritos, lista de espera y nuevo horario

Todo bajo `/api/` y con sesión iniciada. Los errores salen como `{code, detail}`; `detail` es un texto para mostrar tal cual.

## Cierre de tutoría

Una tutoría programada pasa a **realizada** (`COMPLETED`) de dos formas:

1. **Automática:** al pasar su hora de fin. Ocurre al abrir la agenda (`GET sessions/mine/`), al pedir métricas, al cancelar o confirmar,
   y con `python manage.py close_sessions` (para un programador de tareas; en Render, un Cron Job).
2. **Confirmada:** `POST sessions/<id>/confirm/`, desde que la tutoría empieza. Se cierra cuando confirman el tutor y al menos un aprendiz
   (en una clase con varias personas no hace falta que confirmen todas).

La tutoría trae `completed_at`, `completion` (`AUTO` o `CONFIRMED`, para que las reseñas puedan pedir la prueba más fuerte) e `i_confirmed`.
Una tutoría realizada no se puede cancelar, y retirar la publicación ya no toca las tutorías realizadas.

## Chat

- `GET sessions/<id>/messages/?after=<id del último que ya tienes>`: los últimos 100, o solo los nuevos.
- `POST sessions/<id>/messages/ {body}`: hasta 500 caracteres. Solo participantes y solo mientras la tutoría está programada (después el historial se puede leer).

Antes de guardar, se oculta: correos, teléfonos y números de 7 o más dígitos (cédulas, cuentas), números de tarjeta,
enlaces de WhatsApp, Telegram, Instagram y similares, y claves o PIN dichos con palabras ("mi clave es …"). La respuesta trae `was_filtered` y,
si hubo cambios, un `notice` para mostrarle a quien escribió. Los enlaces de videollamada (Meet, Zoom) pasan. Un precio largo como "1.500.000" también se oculta.

## Favoritos

- `PUT tutors/<id>/favorite/` sigue a un tutor (repetirlo no hace nada) y `DELETE` lo deja de seguir.
- `GET favorites/` lista los tutores que sigo (solo los que siguen aprobados).
- `GET favorites/offers/` lista las clases abiertas de esos tutores.

## Lista de espera y entregar un cupo

- `POST posts/<id>/waitlist/` entra a la fila de una clase llena; `DELETE` sale. `GET waitlist/mine/` muestra mi lugar (`position`) y, si ya me dieron el cupo, `PROMOTED`.
- `POST posts/<id>/leave/` entrega mi cupo confirmado (antes de que empiece la clase). El cupo pasa al primero de la fila que no tenga cruce de horario; a quien tenga cruce se le omite. No devuelve dinero: si ya había pagado, el pago queda por reembolsar para la administración. Responde `NOT_ENROLLED` si no hay ni postulación ni tutoría de esa persona en la clase; una postulación aceptada cuenta aunque la tutoría esté cancelada o le falte el participante. Un pago que todavía no se aprobó no es un cupo y no se puede entregar.

## Nuevo horario con acuerdo de las dos partes

Solo para tutorías de dos personas que no han empezado.

- `POST sessions/<id>/reschedule/ {starts_at, ends_at}` propone. Solo puede haber una propuesta pendiente. `GET` la devuelve (o `null`) y `sessions/mine/` la trae en `pending_reschedule`.
- La otra persona responde con `POST reschedules/<id>/accept/` o `/reject/`. Quien propuso puede retirarla con `/withdraw/`.
- Al aceptar se vuelve a comprobar que ambos estén libres (BR-10); recién ahí cambia el horario para los dos.

## Búsqueda y recomendación con IA

Ver [ASISTENTE-IA.md](ASISTENTE-IA.md).

## Reseñas y moderación

- `POST /api/sessions/<id>/review/ {rating: 1-5, comment?}`: el aprendiz califica al tutor de una tutoría **realizada**. Una vez por tutoría.
  Errores: 403 `NOT_LEARNER` (el tutor no se reseña), 409 `NOT_COMPLETED`, 409 `ALREADY_REVIEWED`, 400 calificación inválida.
  El comentario se guarda sin teléfonos, correos ni enlaces de contacto (mismo filtro del chat).
- `GET /api/tutors/<id>/reviews/` (público): `{average, count, results[]}` con las reseñas visibles (las 50 más recientes). El nombre sale abreviado ("Laura G.").
- Promedio real: `rating_avg` (null si no hay reseñas, no 0) y `rating_count` en `/api/tutors/`, `/api/accounts/<id>/`, `/api/accounts/me/` y en quien se postula. Solo cuentan las reseñas visibles.
- `GET /api/sessions/mine/` trae `my_review` (o null) para saber si ya reseñé.
- Moderación (solo administradores): `GET /api/admin/reviews/?status=VISIBLE|HIDDEN`, `POST /api/admin/reviews/<id>/hide/ {reason}` (motivo obligatorio, mínimo 5 caracteres)
  y `POST /api/admin/reviews/<id>/restore/`. Cada acción queda en el registro de auditoría. Una reseña oculta no cuenta en el promedio ni se muestra, y quien la escribió no puede escribir otra.
  También se puede moderar desde el admin de Django (acciones "Ocultar" y "Restaurar").
