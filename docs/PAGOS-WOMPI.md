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
| `WOMPI_PRIVATE_KEY` | Llave privada (`prv_test_…`). Solo consulta transacciones para sincronizar pagos. La plataforma no la usa para devolver dinero. |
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

**El sistema nunca devuelve dinero.** Devolver es una decisión de la administración, y la hace por fuera de la plataforma: desde el panel de Wompi o por transferencia. Luego marca el pago en el panel de reembolsos (`GET admin/payments/refunds/`):

- `POST admin/payments/<id>/mark-refunded/` marca el pago como devuelto (`REFUNDED`) y deja el registro en la auditoría. No llama a Wompi ni a Pagos a Terceros.
- Marcar se hace una sola vez. Un pago ya `REFUNDED` responde 409 con el código `ALREADY_REFUNDED` y no cambia nada. Un pago sin reembolso pendiente responde 400 con el código `STATE`.
- `REFUNDED` es terminal. Ningún evento lo vuelve a pendiente (cancelar de nuevo, entregar el cupo o un webhook de Wompi o de Pagos a Terceros). El panel no le ofrece acciones.
- `POST admin/payments/<id>/refund/` ya no existe (responde 404). Hasta el 14 dic 2026 ejecutaba la devolución con Wompi. Se retiró después de que Wompi respondiera 422 en producción.

Antes de marcar, la administración revisa el pago en el panel de Wompi, por si la devolución ya se hizo allí. Los pagos con un envío de devolución por Pagos a Terceros hecho antes del cambio se tratan en la sección siguiente.

## Pagos con devolución enviada antes del 14 dic 2026

Antes del cambio, `refund/` pedía el reembolso a la API de Reembolsos y, si Wompi lo rechazaba con certeza, enviaba el monto al celular de quien pagó por Pagos a Terceros (Nequi y, si Nequi se rechazaba, Bre-B). Ese envío ya no se hace. Quedan dos casos para revisar:

- **Candado** (`refund_dispersion_attempted_at`). El pago tiene un envío intentado y no tiene veredicto de Wompi, por ejemplo tras un timeout. El pago sigue en el panel. La administración lo revisa en el panel de Wompi y lo marca con `mark-refunded/`, una sola vez. El candado no bloquea esa marca: solo sirve para asociar el veredicto del webhook.
- **Veredicto de Wompi** (`POST payments/wompi/payouts/webhook/`). Un `CONFIRMED` (`APPROVED` o `TOTAL_PAYMENT`) deja `refund_verdict = CONFIRMED`. Si el pago seguía pendiente, pasa a `REFUNDED`. Un `FAILED`, `REJECTED`, `NOT_APPROVED` o `PARTIAL_PAYMENT` devuelve el pago a `PENDING` con el motivo, salvo que ya esté `REFUNDED`. Si ya está devuelto, no se reabre: el veredicto queda guardado y en el log (`Devolución del pago … No se reabre`), para que alguien lo revise en Wompi. Gana el primer veredicto, el monto del evento debe ser `amount_in_cents`, y el sistema nunca reenvía el dinero.

Pruebas: `payments/test_refund_dispersions.py` (veredicto del webhook) y `payments/tests.py` (`AdminRefundTests`: la devolución no llama a Wompi, marcar dos veces da conflicto, y un pago devuelto no tiene acciones).

## Sin apartado de cupo

Desde el cambio que quitó el apartado, no existe el estado `AWAITING_PAYMENT` ni el plazo de 30 minutos. La migración `tutoring/0004_release_awaiting_payment` liberó las reservas que quedaron de antes sin confirmarlas: una oferta pasa a `RELEASED`, y una solicitud vuelve a `PENDING`. Ningún pago pendiente de esas reservas se confirmó por la migración.

`python manage.py sync_pending_payments` (timer cada 5 min, ver [DESPLIEGUE-VPS.md](DESPLIEGUE-VPS.md)) solo consulta a Wompi los pagos pendientes.

## Reparto 70/30 y precio mínimo

- **Reparto:** el tutor recibe el 70 % de lo que pagaron los aprendices de su tutoría, y la plataforma se queda con el 30 %. El monto del tutor se fija al crear la solicitud (`PayoutRequest.tutor_amount`), con `payments.models.tutor_share`. Se redondea hacia abajo a pesos enteros, así que nunca se paga más del 70 %: $20.000 cobrados dan $14.000 al tutor; $14.999 dan $10.499.
- **Monto cobrado:** `PayoutRequest.amount` sigue siendo lo cobrado. Si ese valor cambia después de aprobar (pago anulado o reembolsado), no se envía el pago.
- **Solicitudes anteriores al reparto:** la migración `payments/0009` copia lo cobrado en `tutor_amount`. Esas solicitudes siguen con el 100 %, como se acordó al pedirlas.
- **Precio mínimo pagado:** $15.000 COP. Una publicación pagada por debajo se rechaza al crearla o al cambiar su precio (`tutoring/limits.py`). Gratis ($0) sigue permitido.
- **Publicaciones anteriores:** las de $2.000 o de cualquier monto anterior siguen visibles y pagables. Editarlas sin cambiar el precio no las invalida; el mínimo solo se revisa cuando el precio cambia.

## Pago a tutores por Pagos a Terceros

Es el único envío automático de dinero por Pagos a Terceros.

Cuando el administrador aprueba la solicitud de pago de un tutor (con sus evidencias y las opiniones de quienes pagaron), la plataforma envía el dinero al tutor por Pagos a Terceros de Wompi. No hace falta transferir a mano.

Flujo:

1. `payouts.approve` aprueba la solicitud y confirma el cambio en la base de datos. Después, fuera de esa transacción, llama a `payments/dispersions.py`.
2. Se toma el celular del perfil del tutor y se normaliza a 10 dígitos que empiezan por 3 (acepta `+57`, espacios y guiones). Si no es válido, no se llama a Wompi.
3. Primero se intenta **Nequi**: una transferencia bancaria al celular, con el `bankId` de Nequi (código 1507) que sale de `GET /banks`.
4. Si Wompi **rechaza con seguridad** la transferencia a Nequi (validación, permisos, banco no listado o transacción fallida), se intenta **Bre-B**: `POST /v2/breb/keys/resolve` confirma que el celular tiene llave activa y luego se dispersa con `key` igual al celular.
5. Si sale, la solicitud pasa a `SENT` con `transfer_reference = "Wompi Nequi <id>"` (o `Wompi Bre-B <id>`) y el correo al tutor dice «Enviamos tu pago por Wompi». Si no sale, la solicitud queda `APPROVED` con el motivo en `dispersion_error` (lo ven el admin de Django y la API de administración) y el administrador la envía a mano con `mark_sent`, como antes.

Reglas de seguridad del envío:

- **Nunca dos veces.** Antes de llamar a Wompi se guarda `dispersion_attempted_at`. Una solicitud que ya intentó el envío no vuelve a llamar a Wompi, aunque se repita la aprobación o el proceso falle a mitad.
- **Clave de idempotencia derivada.** Nequi usa `ih-payout-<id solicitud>-nequi` y Bre-B usa `ih-payout-<id solicitud>-breb`. Wompi guarda cada clave 24 h y responde 409 si se repite.
- **Sin pasar a Bre-B por dudas.** Un timeout, un 5xx o un 409 no dicen si Wompi creó la dispersión. En esos casos no se intenta Bre-B (pagaría dos veces). El motivo dice que hay que revisar el panel de Wompi antes de transferir a mano.
- **Sin credenciales, nada cambia.** Si faltan `WOMPI_PAYOUTS_API_KEY` o `WOMPI_PAYOUTS_USER_PRINCIPAL_ID`, no se hace ninguna llamada: el pago se envía a mano como hasta ahora.
- **Monto en centavos.** Wompi recibe `amount = pesos × 100`. La solicitud se aprueba por el monto cobrado; si ese monto cambió (pago anulado o reembolsado) después de aprobar, no se envía.

Variables (solo nombres en `backend/.env.example`; los valores van en el VPS y nunca en el repo):

| Variable | Obligatoria | Qué es |
|---|---|---|
| `WOMPI_PAYOUTS_API_KEY` | Sí | `x-api-key` de Pagos a Terceros. Es distinta de las llaves de recaudo. |
| `WOMPI_PAYOUTS_USER_PRINCIPAL_ID` | Sí | `user-principal-id` (UUID) del usuario que dispersa. |
| `WOMPI_PAYOUTS_ACCOUNT_ID` | No | Cuenta de origen (`accountId`). Si falta, se busca en `GET /accounts` la única Wompi Cuenta activa. |
| `WOMPI_PAYOUTS_BASE_URL` | No | Por defecto: `https://api.payouts.wompi.co` en producción o `https://api.sandbox.payouts.wompi.co` en sandbox (según `WOMPI_ENV`). Acepta la raíz o la URL con `/v2`. |
| `WOMPI_PAYOUTS_EVENTS_SECRET` | No para enviar; sí para recibir eventos | Secreto de eventos de Pagos a Terceros (Desarrolladores › Pagos a Terceros › Secretos de integración). No es `WOMPI_EVENTS_SECRET` (recaudo). Sin él, `POST payments/wompi/payouts/webhook/` responde 503. |

Comisión: Wompi cobra al saldo de la Wompi Cuenta por cada dispersión exitosa **$1.849 + 0,4 % + IVA**, además del monto. El tutor recibe el 70 % de lo cobrado, y el comercio (la plataforma) absorbe la comisión de Wompi con su 30 %. Ejemplo: en una tutoría con $50.000 cobrados, el tutor recibe $35.000 y la dispersión cuesta al comercio unos $2.438 (1.849 + 200 de 0,4 %, más 19 % de IVA sobre 2.049). Si el saldo no alcanza, Wompi rechaza la dispersión y el pago queda para envío a mano.

Lo que no está verificado (revisar en sandbox antes de activar):

- La forma de respuesta de `GET /banks` y `GET /accounts`. La documentación de consultas las publica bajo `/v1`, así que el cliente usa `/v1` para ellas y `/v2` para `POST /payouts` y `POST /breb/keys/resolve`. Si Wompi publica las dos en `/v2`, basta cambiar `QUERY_VERSION`.
- Que Nequi aparezca en `GET /banks` con `code` 1507 o con «NEQUI» en el nombre. El código busca ambas cosas.
- Que la cuenta de la Wompi Cuenta se identifique por «WOMPI» en algún campo de `GET /accounts`. Si no aparece una sola, se pide `WOMPI_PAYOUTS_ACCOUNT_ID`.
- La validación de titular de Bre-B (`holder`) no se envía: el sistema no guarda el documento del tutor, así que no puede comprobar que el celular es suyo. El dinero va al celular que el tutor puso en su perfil, y el nombre que devuelve Wompi viene enmascarado.

Eventos de Pagos a Terceros (confirmación por webhook):

- **URL en el panel de Wompi** (Desarrolladores › Pagos a Terceros, una por ambiente): `https://api.129.213.100.174.sslip.io/api/payments/wompi/payouts/webhook/` (`POST`, en la ruta `payments/wompi/payouts/webhook/`). Es distinta de la de recaudo (`payments/wompi/webhook/`). Wompi reintenta hasta 3 veces si no recibe un `2xx`.
- **Eventos:** `payout.updated` (estado del lote) y `transaction.updated` (estado de la transferencia; trae `payoutId`).
- **Firma:** `SHA256(valores de signature.properties en ese orden + timestamp + WOMPI_PAYOUTS_EVENTS_SECRET)`, comparada con el encabezado `X-Event-Checksum` y con `signature.checksum`. Los `properties` se leen de cada evento, no se fijan en el código. Sin secreto responde 503; firma inválida, 403.
- **Qué hace con cada veredicto** (`payments/payouts.py`, `apply_wompi_event`). Solo los estados finales cambian algo; `PENDING`, `PROCESSING` y `PENDING_APPROVAL` se ignoran.
  - `APPROVED` o `TOTAL_PAYMENT`: el envío queda confirmado. Si la solicitud ya estaba `SENT`, no cambia. Si seguía `APPROVED` (el envío quedó sin registrar por un timeout), pasa a `SENT` para que nadie la transfiera a mano otra vez.
  - `FAILED`, `REJECTED`, `NOT_APPROVED` o `PARTIAL_PAYMENT`: si la solicitud estaba `SENT` por Wompi, vuelve a `APPROVED` (revisión manual) con el motivo de Wompi en `dispersion_error`. Nunca se reenvía sola: `dispersion_attempted_at` ya está marcado.
  - Si la solicitud ya la transfirió el administrador a mano y Wompi también confirma el envío, `dispersion_error` avisa de posible pago doble.
- **Guardado:** el veredicto queda en `PayoutRequest.wompi_status`. Un evento repetido con el mismo resultado no cambia nada. Un veredicto contrario al ya guardado se registra en el log y no se aplica (gana el primero).
- **Búsqueda:** por `payoutId` de la transacción o por el id del lote, contra `wompi_payout_id` guardado al dispersar. Si no hay coincidencia, por la referencia que mandamos (`ih-payout-<id>-nequi` o `-breb`). Una referencia o id desconocidos responden 200 y no cambian nada.
- **Monto:** el evento debe traer `amountInCents = tutor_amount × 100`. Si no coincide, se ignora y se registra.
- **Respuesta:** 200 sin llamar a Wompi. Si la base de datos falla, responde 500 y Wompi reintenta.

Lo que no está verificado todavía en sandbox: que `payout.id` del evento `payout.updated` sea el mismo `payoutId` que devuelve `POST /payouts`. El código busca por los dos (id y referencia) y no aplica un evento cuyo id no coincide con el guardado. Antes de activar en producción conviene revisar un lote real.

Activar en producción: poner `WOMPI_PAYOUTS_API_KEY` y `WOMPI_PAYOUTS_USER_PRINCIPAL_ID` (y `WOMPI_PAYOUTS_ACCOUNT_ID` si se quiere fijar la cuenta) en el entorno del backend del VPS y reiniciar. Sin esas dos variables, el comportamiento es el de siempre.

## Pendientes y avisos

- La API de Reembolsos V2 está documentada solo para Panamá y Sandbox, y respondió 422 en producción (14 dic 2026). La plataforma ya no la llama. Las devoluciones las hace la administración por fuera. Si Wompi la habilita para el comercio, usarla sería una decisión nueva del equipo.
- Una devolución por Pagos a Terceros marca el pago `REFUNDED` al aceptar Wompi el envío, como una solicitud de tutor marca `SENT`. Si el webhook reporta un fallo después, el pago vuelve a `PENDING`. La forma de estos eventos no se ha verificado en sandbox con un lote real de devolución.
- Wompi imprime en su página de eventos un hash de ejemplo (`3476DDA5…`) que no corresponde a la cadena que muestra. Esta integración sigue el algoritmo descrito, y la prueba de `payments/tests.py` lo documenta.
- El front no lleva ninguna llave de Wompi: usa la `checkout_url` que entrega el backend, ya firmada. Pasar de pruebas a producción es solo cambiar las variables del backend (`WOMPI_ENV=production` y las llaves reales del comercio).
