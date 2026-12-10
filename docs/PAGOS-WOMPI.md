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

1. El aprendiz de una tutoría programada llama `POST payments/checkout/ {session_id}`. El monto es el precio publicado (`Post.price`, en pesos; Wompi lo recibe en centavos).
   Responde `checkout_url`: la dirección del checkout de Wompi con la firma de integridad `SHA256(referencia + monto + moneda + secreto de integridad)`.
2. La persona paga en Wompi. Cada intento lleva su propia referencia (Wompi no deja repetirlas).
3. Wompi avisa a `POST payments/wompi/webhook/`. Se acepta solo si el checksum coincide: `SHA256(valores de signature.properties en ese orden + timestamp + secreto de eventos)`,
   comparado en tiempo constante y, si viene, igual al encabezado `X-Event-Checksum`. Se ignoran eventos con monto o moneda distintos al pago.
   Responde 403 si la firma no cuadra y 503 si falta el secreto (Wompi reintenta).
4. `GET payments/sessions/<id>/` da el estado: para el aprendiz `NOT_PAID`, `PENDING`, `PAID`, `DECLINED`, `REFUND_PENDING` o `REFUNDED`; el tutor ve los pagos de sus aprendices.
   `GET payments/mine/` lista mis pagos.

## Reembolso por cancelación

Si se cancela la tutoría (o se retira la publicación, o un aprendiz entrega su cupo), los pagos aprobados quedan "por reembolsar" y se pide el reembolso total a Wompi (`POST /v1/refunds`).
Si Wompi no responde o no lo acepta, el pago queda `PENDING` con el motivo y aparece en `GET admin/payments/refunds/`: la administración lo reintenta o lo marca como hecho a mano
(queda en el registro de auditoría). Un reembolso nunca se pide dos veces.

## Pendientes y avisos

- La documentación de Wompi describe la API de reembolsos V2 en su sección de Sandbox. Antes de pasar a producción hay que confirmar con Wompi que está habilitada para el comercio.
- Wompi imprime en su página de eventos un hash de ejemplo (`3476DDA5…`) que no corresponde a la cadena que muestra. Esta integración sigue el algoritmo descrito, y la prueba de `payments/tests.py` lo documenta.
- El front no lleva ninguna llave de Wompi: usa la `checkout_url` que entrega el backend, ya firmada. Pasar de pruebas a producción es solo cambiar las variables del backend (`WOMPI_ENV=production` y las llaves reales del comercio).
