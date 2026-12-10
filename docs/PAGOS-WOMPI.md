# Pagos con Wompi

Integración con el checkout web de Wompi (Colombia), probada contra los ejemplos de su documentación:
[Widget y Checkout Web](https://docs.wompi.co/en/docs/colombia/widget-checkout-web/),
[Eventos](https://docs.wompi.co/en/docs/colombia/eventos/) y [Reembolsos V2](https://docs.wompi.co/en/docs/colombia/reembolsos-sandbox/).

## Configuración

Solo por variables de entorno (`backend/.env.example` las lista sin valores). Sin ellas los pagos quedan apagados y `POST payments/checkout/` responde 503.

| Variable | Qué es |
|---|---|
| `WOMPI_ENV` | `sandbox` (pruebas) o `production`. |
| `WOMPI_PUBLIC_KEY` | Llave pública (`pub_test_…` en pruebas). |
| `WOMPI_PRIVATE_KEY` | Llave privada (`prv_test_…`). Solo se usa para reembolsos. |
| `WOMPI_EVENTS_SECRET` | Secreto de eventos. Firma los webhooks. No es la llave privada. |
| `WOMPI_INTEGRITY_SECRET` | Secreto de integridad. Firma el checkout. |
| `WOMPI_REDIRECT_URL` | Página del front a la que vuelve la persona después de pagar: `https://<tu-sitio>/pago/resultado` (Wompi le agrega `?id=<transacción>`). Esa pantalla consulta el estado real al backend. |

Las llaves y secretos salen del panel de Wompi (comercios.wompi.co → Desarrolladores). **Nunca** van en el repositorio.
En el panel también hay que registrar la URL de eventos de cada ambiente: `https://<tu-api>/api/payments/wompi/webhook/`.

## Flujo

1. Con precio, el cupo se paga antes de confirmarse. Tomar un cupo de una oferta, elegir a un tutor en una solicitud abierta o aceptar una solicitud directa deja el cupo **reservado 30 minutos** (`AWAITING_PAYMENT`, `payment_due_at`). Mientras tanto no hay tutoría, participante, correo ni aviso de confirmación.
   El aprendiz llama `POST payments/checkout/ {response_id}` con la reserva. (Con `{session_id}` sigue funcionando para una tutoría ya agendada.) El monto es el precio publicado (`Post.price`, en pesos; Wompi lo recibe en centavos).
   Responde `checkout_url`: la dirección del checkout de Wompi con la firma de integridad `SHA256(referencia + monto + moneda + secreto de integridad)`.
   Sin llaves de Wompi, una tutoría con precio responde 503 `PAYMENTS_DISABLED` y no se confirma gratis.
2. La persona paga en Wompi. Cada intento lleva su propia referencia (Wompi no deja repetirlas).
3. Wompi avisa a `POST payments/wompi/webhook/`. Se acepta solo si el checksum coincide: `SHA256(valores de signature.properties en ese orden + timestamp + secreto de eventos)`,
   comparado en tiempo constante y, si viene, igual al encabezado `X-Event-Checksum`. Se ignoran eventos con monto o moneda distintos al pago.
   Responde 403 si la firma no cuadra y 503 si falta el secreto (Wompi reintenta).
   Un pago aprobado confirma el cupo: se agenda la tutoría y se disparan los avisos una sola vez. Si la reserva ya venció o el cupo se perdió, el pago se reembolsa completo.
   Un pago rechazado libera el cupo de inmediato.
4. `GET payments/reservations/mine/` lista las reservas que esperan pago (aprendiz con su estado de pago; tutor solo como aviso). `GET payments/sessions/<id>/` da el estado: para el aprendiz `NOT_PAID`, `PENDING`, `PAID`, `DECLINED`, `REFUND_PENDING` o `REFUNDED`; el tutor ve los pagos de sus aprendices.
   `GET payments/mine/` lista mis pagos.

## Reembolso por cancelación

Si se cancela la tutoría (o se retira la publicación), si un aprendiz entrega su cupo o libera una reserva ya pagada, o si llega un cobro duplicado o tardío, el pago aprobado queda "por reembolsar" (`refund_status = PENDING`).
**El sistema nunca devuelve dinero por su cuenta.** La devolución la decide el administrador desde el panel de reembolsos (`GET admin/payments/refunds/`):
- `POST admin/payments/<id>/refund/` ejecuta el reembolso total con Wompi (`POST /v1/refunds`) solo cuando el administrador lo pide. Si Wompi no responde o no lo acepta, el pago queda `PENDING` con el motivo y se puede reintentar.
- `POST admin/payments/<id>/mark-refunded/` marca como devuelto un pago que se devolvió por fuera de la plataforma (queda en el registro de auditoría).

Un reembolso que ya está `REFUNDED` o `PROCESSING` no se vuelve a pedir.

## Vencimiento de reservas

Una reserva sin pago vence a los 30 minutos (o al empezar la clase, lo que pase antes). Al vencer:
- Oferta: el cupo vuelve a estar libre y la persona puede tomarlo otra vez; quien venía de la lista de espera pierde su turno.
- Solicitud abierta: el tutor vuelve a la lista de postulaciones y el aprendiz puede elegirlo de nuevo.
- Solicitud directa: la solicitud vuelve a estar pendiente para el tutor, que puede aceptarla otra vez.

Se libera de forma perezosa al leer o escribir, y en el comando `python manage.py sync_pending_payments` (timer cada 5 min, ver [DESPLIEGUE-VPS.md](DESPLIEGUE-VPS.md)).

## Pendientes y avisos

- La documentación de Wompi describe la API de reembolsos V2 en su sección de Sandbox. Antes de pasar a producción hay que confirmar con Wompi que está habilitada para el comercio.
- Wompi imprime en su página de eventos un hash de ejemplo (`3476DDA5…`) que no corresponde a la cadena que muestra. Esta integración sigue el algoritmo descrito, y la prueba de `payments/tests.py` lo documenta.
- El front no lleva ninguna llave de Wompi: usa la `checkout_url` que entrega el backend, ya firmada. Pasar de pruebas a producción es solo cambiar las variables del backend (`WOMPI_ENV=production` y las llaves reales del comercio).
