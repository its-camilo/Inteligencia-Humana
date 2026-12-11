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

1. Con precio, el cupo no se aparta. Quien paga (`POST payments/checkout/`) elige uno de estos campos:
   - `{post_id}`: tomar el cupo de una oferta con precio.
   - `{response_id}`: pagar una solicitud con el tutor elegido (en una solicitud abierta) o aceptado (en una solicitud directa). Solo lo paga quien pidió la tutoría.
   - `{session_id}`: pagar una tutoría ya agendada (caso legado).
   El checkout crea solo el intento de pago. No crea postulación, tutoría, participante, chat, calendario ni aviso, y no ocupa cupo. El monto es el precio publicado (`Post.price`, en pesos; Wompi lo recibe en centavos).
   Responde `checkout_url`: la dirección del checkout de Wompi con la firma de integridad `SHA256(referencia + monto + moneda + secreto de integridad)`.
   Sin llaves de Wompi responde 503 `PAYMENTS_DISABLED` y no se confirma nada gratis.
2. La persona paga en Wompi. Cada intento lleva su propia referencia (Wompi no deja repetirlas).
   Si abandona Wompi y vuelve atrás, no queda nada que limpiar: el intento pendiente no ocupa cupo y puede intentarlo de nuevo.
3. Wompi avisa a `POST payments/wompi/webhook/`. Se acepta solo si el checksum coincide: `SHA256(valores de signature.properties en ese orden + timestamp + secreto de eventos)`,
   comparado en tiempo constante y, si viene, igual al encabezado `X-Event-Checksum`. Se ignoran eventos con monto o moneda distintos al pago.
   Responde 403 si la firma no cuadra y 503 si falta el secreto (Wompi reintenta).
   Solo un pago aprobado al 100% confirma el cupo, y se revisa entonces la capacidad y el horario con bloqueo de la publicación y de las cuentas:
   - Si hay cupo y no hay cruce de horario: se crea la postulación aceptada (o se elige al tutor), se agenda la tutoría y se disparan los avisos una sola vez.
   - Si ya no hay cupo, hay cruce de horario, la clase está cerrada o el pago es duplicado: el pago queda aprobado y `REFUND_PENDING`. No se confirma el cupo y el administrador decide la devolución.
   Un pago rechazado o con error no confirma nada y la persona puede intentarlo otra vez.
4. `GET payments/posts/<id>/` da el estado de pago de quien consulta para una publicación: `NOT_PAID`, `PAID`, `DECLINED`, `REFUND_PENDING` o `REFUNDED`. Un pago pendiente se muestra como `NOT_PAID`. `POST payments/confirm/ {post_id}` (o `{session_id}`) consulta a Wompi al volver del checkout. `GET payments/sessions/<id>/` da el estado de una tutoría agendada, y `GET payments/mine/` lista mis pagos.

## Reembolso por cancelación

Si se cancela la tutoría (o se retira la publicación), si un aprendiz entrega su cupo o libera una reserva ya pagada, o si llega un cobro duplicado o tardío, el pago aprobado queda "por reembolsar" (`refund_status = PENDING`).
**El sistema nunca devuelve dinero por su cuenta.** La devolución la decide el administrador desde el panel de reembolsos (`GET admin/payments/refunds/`):
- `POST admin/payments/<id>/refund/` ejecuta el reembolso total con Wompi (`POST /v1/refunds`) solo cuando el administrador lo pide. Si Wompi no responde o no lo acepta, el pago queda `PENDING` con el motivo y se puede reintentar.
- `POST admin/payments/<id>/mark-refunded/` marca como devuelto un pago que se devolvió por fuera de la plataforma (queda en el registro de auditoría).

Un reembolso que ya está `REFUNDED` o `PROCESSING` no se vuelve a pedir.

## Sin apartado de cupo

Desde el cambio que quitó el apartado, no existe el estado `AWAITING_PAYMENT` ni el plazo de 30 minutos. La migración `tutoring/0004_release_awaiting_payment` liberó las reservas que quedaron de antes sin confirmarlas: una oferta pasa a `RELEASED`, y una solicitud vuelve a `PENDING`. Ningún pago pendiente de esas reservas se confirmó por la migración.

`python manage.py sync_pending_payments` (timer cada 5 min, ver [DESPLIEGUE-VPS.md](DESPLIEGUE-VPS.md)) solo consulta a Wompi los pagos pendientes.

## Pendientes y avisos

- La documentación de Wompi describe la API de reembolsos V2 en su sección de Sandbox. Antes de pasar a producción hay que confirmar con Wompi que está habilitada para el comercio.
- Wompi imprime en su página de eventos un hash de ejemplo (`3476DDA5…`) que no corresponde a la cadena que muestra. Esta integración sigue el algoritmo descrito, y la prueba de `payments/tests.py` lo documenta.
- El front no lleva ninguna llave de Wompi: usa la `checkout_url` que entrega el backend, ya firmada. Pasar de pruebas a producción es solo cambiar las variables del backend (`WOMPI_ENV=production` y las llaves reales del comercio).
