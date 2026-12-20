# Correos de tutorías (Gmail)

La app `backend/notifications` manda correos al tutor y a los estudiantes de cada tutoría:

| Correo | Cuándo sale |
|---|---|
| Confirmación | Al agendar (aceptar una postulación o solicitud directa, o tomar un cupo; con pago, cuando Wompi lo aprueba). Un solo correo por inscripción. Incluye el precio (gratuita o en COP). No sale si la inscripción no está confirmada (pago pendiente, lista de espera, postulación sin aceptar) |
| Recordatorio 24 h | 24 horas antes del inicio |
| Recordatorio 1 h | 1 hora antes del inicio |
| Cancelación | Al cancelar la tutoría o retirar la publicación. Quien entrega su cupo recibe el aviso solo él |

No se escribe a cuentas demo (correo que empieza por `demo.`). Los correos nunca incluyen teléfono ni correo de la otra persona.

## Cómo funciona

1. Al agendar o cancelar, la app deja filas en la tabla `notifications_notification` (la "bandeja de salida"), dentro de la misma transacción del hecho.
2. El comando `send_due_notifications` envía lo que ya venció. No lo hace la petición web.
3. **Idempotencia**: hay una sola fila por (tutoría, tipo, destinatario, horario). Repetir una señal o correr el comando dos veces no repite correos.
4. **Reintentos**: si Gmail falla por algo temporal (red, 5xx, límite de uso), el correo se reintenta a los 5 min, 15 min, 1 h, 3 h y 6 h; después queda `FAILED`. Un error permanente (dirección inválida) falla de una vez.
5. Un recordatorio que ya no sirve (tutoría cancelada, horario cambiado, la persona salió, o llegaría muy tarde) se marca `SKIPPED` y no se envía.
6. **Sin credenciales** los correos se quedan en cola (`PENDING`) y el comando termina bien diciendo qué variables faltan. Al configurarlas, salen los que sigan vigentes.
7. Si Google rechaza las credenciales (token revocado), el comando termina con error y no gasta intentos de los correos.

Garantía: es "al menos una vez". Si el proceso muere justo después de que Gmail aceptó un correo y antes de anotarlo, tras 15 minutos se reintenta y la persona podría recibirlo dos veces. Es raro y preferible a perderlo.

## Qué credenciales faltan para activarlo

Cuatro variables de entorno (en Render: panel del servicio → Environment; local: `backend/.env`, que no se versiona):

| Variable | Qué es |
|---|---|
| `GMAIL_SENDER` | Dirección de la cuenta remitente dedicada, p. ej. `tutorias.ih@gmail.com` |
| `GMAIL_CLIENT_ID` | ID de cliente OAuth de Google (tipo "Aplicación web") |
| `GMAIL_CLIENT_SECRET` | Secreto de ese cliente |
| `GMAIL_REFRESH_TOKEN` | Refresh token de la cuenta remitente con el permiso `gmail.send`. **Secreto** |

Opcional: `APP_URL` (dirección pública del front, sin barra final) para el enlace "Ver mis tutorías".

### Sacar el refresh token (una vez)

1. Crea o elige una cuenta Gmail **dedicada** solo a enviar estos correos.
2. En [console.cloud.google.com](https://console.cloud.google.com), en un proyecto, habilita **Gmail API**.
3. *Pantalla de consentimiento de OAuth*: agrega el permiso `https://www.googleapis.com/auth/gmail.send` y la cuenta remitente como usuario de prueba. Importante: en modo *Prueba* los refresh tokens **caducan a los 7 días**; para uso continuo hay que publicar la app en Google Cloud.
4. *Credenciales → ID de cliente OAuth → Aplicación web*, con `https://developers.google.com/oauthplayground` como URI de redirección autorizada.
5. Entra a [OAuth Playground](https://developers.google.com/oauthplayground), engranaje → *Use your own OAuth credentials* y pega el ID y el secreto. Elige el permiso `gmail.send`, autoriza **con la cuenta remitente** y pulsa *Exchange authorization code for tokens*. Copia el `refresh_token`.
6. Pon las cuatro variables en el entorno. No las pegues en el repo, en un issue ni en el chat.

Para comprobarlo: `python manage.py send_due_notifications`. Debe decir cuántos enviados; si dice "Gmail sin configurar", lista cuáles faltan.

Si los correos de la UNAL filtran como spam los que salen de un Gmail, conviene pedir a la DNTIC que permita el remitente.

## Programarlo cada 5 a 10 minutos

El comando también pone recordatorios a tutorías que ya estaban agendadas antes de existir la cola, así que es seguro correrlo siempre completo.

**cron**
```
*/5 * * * * cd /ruta/backend && .venv/bin/python manage.py send_due_notifications && .venv/bin/python manage.py sync_pending_payments
```

**systemd timer** (`/etc/systemd/system/ih-notifications.service` y `.timer`)
```ini
[Unit]
Description=Inteligencia Humana: correos de tutorias

[Service]
Type=oneshot
WorkingDirectory=/ruta/backend
EnvironmentFile=/ruta/backend/.env
ExecStart=/ruta/backend/.venv/bin/python manage.py send_due_notifications
```
```ini
[Unit]
Description=Correos de tutorias cada 5 minutos

[Timer]
OnBootSec=2min
OnUnitActiveSec=5min
AccuracySec=30s

[Install]
WantedBy=timers.target
```
`sudo systemctl enable --now ih-notifications.timer`

**Render**: un *Cron Job* con comando `python manage.py send_due_notifications` y programación `*/5 * * * *`, con las mismas variables de entorno que el servicio web. El plan gratuito de Render no incluye Cron Jobs; hay que usar un cron externo o un plan de pago.

## Centro de notificaciones dentro de la app

Aparte de los correos, cada persona ve sus avisos en la campana del menú, con un contador de no leídos. Aplica para tutor y estudiante:

| Aviso | Quién lo recibe |
|---|---|
| Solicitud directa recibida | el tutor |
| Postulación recibida a una solicitud abierta | quien publicó |
| Cupo tomado en una clase | el tutor |
| Solicitud aceptada o rechazada | el estudiante |
| Postulación aceptada o no elegida | el tutor que se postuló |
| Cupo obtenido desde la lista de espera | quien estaba en la fila |
| Tutoría cancelada, aprendiz que entrega su cupo | la otra parte (quien actúa no recibe aviso de lo suyo) |
| Recordatorio 24 horas y 1 hora antes | tutor y aprendices |

Los avisos se crean en la misma transacción que el hecho y no llevan correo ni teléfono de nadie. Los recordatorios los crea
`send_due_notifications` (aunque Gmail no esté configurado) y, además, al abrir la lista cada persona recibe los suyos que ya valen. No se duplican.

API (requiere sesión): `GET /api/notifications/` (`unread_count` y los 50 más recientes), `GET /api/notifications/unread-count/`,
`POST /api/notifications/<id>/read/`, `POST /api/notifications/read-all/`. Cada persona solo ve y marca los suyos.

## Ver la cola

En el admin de Django: *Correos*. Estados: `PENDING` (en cola), `SENDING`, `SENT`, `SKIPPED` (ya no aplicaba), `FAILED` (sin más reintentos; `last_error` dice por qué).

**En un VPS con Docker** hay timers listos para `send_due_notifications`, `sync_pending_payments` y `close_sessions`: ver [DESPLIEGUE-VPS.md](DESPLIEGUE-VPS.md).
