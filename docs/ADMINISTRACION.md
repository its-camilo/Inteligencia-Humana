# Administración

Todo bajo `/api/`. Estas rutas solo responden a cuentas administradoras (sin sesión: 401; sin permiso: 403).

## Administrador local (usuario y contraseña)

No usa Google ni correo @unal.edu.co. Tiene sus propios usuario y contraseña, y entra por una ruta aparte.

**Crearlo** (desde `backend/`, con el entorno virtual activo):

```bash
python manage.py create_local_admin --username admin
```

Pide la contraseña por teclado (mínimo 12 caracteres). La contraseña nunca va como argumento: quedaría en el historial de la terminal.
Si el usuario ya existe, el mismo comando cambia su contraseña.

**En Render** (no hay terminal en el plan gratuito): define `LOCAL_ADMIN_PASSWORD` (y opcionalmente `LOCAL_ADMIN_USERNAME`) en el panel.
Al arrancar, el servicio corre `create_local_admin --from-env`. Si la variable no existe, no hace nada. Si la contraseña es muy corta,
el comando falla, lo escribe en el registro y el servicio arranca igual.

**Entrar:** en la pantalla "Ingresar", abre "Soy de la administración" y escribe usuario y contraseña. Por API: `POST auth/admin/ {username, password}`
devuelve los mismos tokens que el ingreso normal. El error es siempre "Usuario o contraseña incorrectos", exista o no el usuario.
Defensa contra adivinar la contraseña: 10 intentos por minuto por IP (`ADMIN_LOGIN_RATE`) y, sin importar la IP, 10 fallos seguidos bloquean ese usuario 15 minutos (responde 429). Un acierto reinicia la cuenta. El bloqueo vive en la memoria del servidor: se reinicia al reiniciar el servicio.

El administrador local también entra a `/admin` (sitio de Django).

## Validación de tutores

Quien activa su perfil de tutor queda **en revisión**. Hasta que se apruebe no puede publicar ofertas, postularse a solicitudes,
recibir solicitudes directas ni aparecer en la búsqueda. Los perfiles que ya existían antes de esta función quedaron aprobados.

| Ruta | Qué hace |
|---|---|
| `GET admin/tutors/?status=PENDING` | Perfiles activados por revisar (`APPROVED` y `REJECTED` también valen). |
| `POST admin/tutors/<id de cuenta>/approve/` `{reason?}` | Aprueba. |
| `POST admin/tutors/<id de cuenta>/reject/` `{reason}` | Rechaza. El motivo es obligatorio (mínimo 5 caracteres) y el tutor lo ve en su perfil. |

Un tutor rechazado que corrige su perfil y lo guarda activo vuelve a "en revisión". También se puede revisar desde `/admin` → Perfiles de tutor.

## Moderación de reseñas

En el panel de administración, la pestaña **Reseñas** lista las calificaciones con quién las escribió y a quién. **Ocultar** pide un motivo (mínimo 5 caracteres):
la reseña deja de contar en el promedio del tutor y de verse en su perfil. **Restaurar** la devuelve. Ambas acciones quedan en el registro de auditoría.

## Registro de auditoría

`GET admin/audit/?action=&actor_id=&page=1` (50 por página, lo más reciente primero). Cada fila dice quién (`actor_label`), qué (`action`),
cuándo (`created_at`), sobre quién o qué (`target_type`, `target_id`, `target_label`) y el detalle (por ejemplo el motivo de un rechazo).

Acciones registradas: ingreso de administrador, aprobar y rechazar tutores, activar y desactivar los datos de prueba, y marcar un reembolso como hecho.
El registro no se edita ni se borra desde la API ni desde `/admin`.

## Métricas

`GET admin/metrics/?from=AAAA-MM-DD&to=AAAA-MM-DD&include_demo=1`. Fechas y `include_demo` son opcionales.

- `users`: total, nuevos en el periodo, tutores aprobados, en revisión y rechazados.
- `sessions`: total, programadas, realizadas, canceladas, tasa de cancelación y `by_subject` (por materia, de más a menos tutorías).
- `cancellations`: tutorías canceladas, tasa, publicaciones retiradas y las materias con más cancelaciones.

Por defecto no cuenta las cuentas de demostración (`demo.*`) ni a los administradores locales.
Las tutorías se ubican en el periodo por su fecha de inicio.

## Reembolsos pendientes

`GET admin/payments/refunds/` lista los reembolsos por hacer (en la pestaña Reembolsos del panel). `POST admin/payments/<id>/refund/` ejecuta la devolución con Wompi, solo cuando el administrador lo pide, y
`POST admin/payments/<id>/mark-refunded/` marca uno que se devolvió por fuera. Nada se devuelve automáticamente. Ver [PAGOS-WOMPI.md](PAGOS-WOMPI.md).

## Datos de prueba

`GET` y `PATCH admin/synthetic-data/ {enabled}` siguen igual. El acceso "Entrar como Valeria" se eliminó (ruta y botón): las cuentas demo ya no sirven para iniciar sesión.
`seed_demo` sigue creando a Valeria y las demás cuentas de ejemplo, ahora con el perfil de tutor aprobado.
