# Modelo de datos

Modelo de datos de Inteligencia Humana en **PostgreSQL**, gestionado por los modelos de Django de cada módulo del backend (ver [[Arquitectura]]). PostgreSQL es la única fuente de verdad del sistema.

## Entidades por módulo

### `accounts`

- **Usuario:** identidad institucional (OAuth UNAL), datos básicos de contacto y rol (estudiante, tutor par, administración). Sin contraseñas propias de estudiantes/tutores.
- **Perfil de tutor:** información pública del tutor par asociada a su usuario.

### `catalog`

- **Materia/asignatura:** entrada del catálogo académico.
- **Oferta de tutoría:** relación entre un tutor par y las materias que tutora.

### `tutoring`

- **Disponibilidad:** franjas semanales (día de la semana de lunes a domingo, o todos los días; hora de inicio y de fin en hora de Bogotá). Se repiten cada semana. Una solicitud directa cabe en una franja solo si empieza y termina el mismo día dentro de sus horas.
- **Sesión/reserva:** estudiante, tutor, materia, fecha/hora y estado (reservada, pagada, cancelada, realizada). Una sesión solo pasa a pagada cuando `payments` confirma el pago.

### `payments`

- **Pago:** sesión asociada, referencia única para Wompi, monto, estado (`pendiente` → `confirmado` → `distribuido`) y datos de la transacción de Wompi.
- **Evento de webhook:** cada evento recibido de Wompi, con su verificación de firma, para auditoría e idempotencia.
- **Distribución:** parte del pago que corresponde al tutor, vía Pagos a Terceros o distribución manual.
- **Evidencia:** comprobante registrado de la distribución manual, asociado al pago/distribución.

### `ai`

- Datos de apoyo del asistente RAG (contexto recuperado y consultas), sin estado del dominio de tutorías ni de pagos. Los modelos se sirven vía OpenRouter.

### `notifications`

- **Notificación/recordatorio:** correo enviado por Gmail (destinatario, sesión relacionada, momento de envío), para no duplicar recordatorios.

## Relaciones principales

```text
Usuario (estudiante) --< Sesión >-- Usuario (tutor par)
Materia -------------< Sesión
Materia -------------< Oferta de tutoría >-- Tutor par
Tutor par -----------< Disponibilidad
Sesión --------------< Pago
Pago ----------------< Evento de webhook
Pago ----------------- Distribución --< Evidencia
Sesión --------------< Notificación
```

## Reglas de integridad

1. **Referencia de pago única:** cada intento de pago tiene una referencia única frente a Wompi; el webhook se procesa de forma idempotente (un evento repetido no duplica confirmación ni distribución).
2. **Doble confirmación:** un pago solo es `confirmado` si coinciden el webhook firmado y la consulta a la API de Wompi en estado, monto y referencia (ver [[Pagos Wompi]]).
3. **Sin solapes:** un tutor no puede tener dos sesiones confirmadas que se crucen en el calendario.
4. **Distribución con respaldo:** una distribución manual solo se marca hecha con su evidencia registrada.
5. **Propiedad y roles:** las consultas se acotan por rol y propiedad en el backend (ver [[Seguridad]] y [[API]]).
6. **Sin datos de tarjetas:** ningún dato de tarjeta se almacena; el cobro ocurre en Wompi.

## Páginas relacionadas

- [[Home]] · [[Arquitectura]] · [[API]] · [[Flujo de trabajo]] · [[Despliegue]] · [[Pagos Wompi]] · [[Seguridad]]
