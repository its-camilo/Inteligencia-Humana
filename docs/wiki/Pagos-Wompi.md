# Pagos Wompi

Los pagos de Inteligencia Humana se procesan con **Wompi** desde el módulo `payments` del backend (Django + DRF, en el Oracle VPS detrás de Caddy). La plataforma **no procesa ni almacena datos de tarjetas**: todo el cobro ocurre en Wompi.

## Checkout

1. El estudiante elige una sesión en el calendario de Tutorías y confirma la reserva.
2. El backend crea el intento de pago asociado a la sesión, con una referencia única, y genera los datos del **checkout de Wompi** (incluida la firma de integridad).
3. El estudiante paga en el checkout de Wompi y regresa a la plataforma.
4. El regreso del navegador **no** confirma el pago: la confirmación válida es la del servidor (webhook + doble confirmación, abajo).

## Webhook

- Wompi notifica el resultado de la transacción a un **webhook** público del backend (expuesto a través de Caddy, ver [[Despliegue]]).
- El backend **verifica la firma** del evento con el secreto de eventos antes de confiar en su contenido.
- El procesamiento es **idempotente**: si Wompi reenvía el mismo evento, el pago no se confirma ni se distribuye dos veces.
- El evento queda registrado para auditoría y conciliación.

## Doble confirmación

Un pago solo se marca como confirmado cuando coinciden **dos fuentes**:

1. El **webhook** firmado de Wompi que reporta la transacción aprobada.
2. La **consulta directa a la API de Wompi** desde el backend, que verifica el estado, el monto y la referencia de la transacción.

Si ambas no coinciden (monto distinto, referencia desconocida, estado no aprobado), el pago no se confirma, la sesión no queda pagada y el caso queda para revisión/conciliación (también apoyada por los *timers* de [[Despliegue]]).

## Pagos a Terceros

- La distribución de fondos al tutor par se apoya en **Pagos a Terceros** de Wompi: de cada pago confirmado, el tutor recibe el 70 % de lo cobrado por la sesión; la plataforma se queda con el 30 %.
- La distribución solo procede sobre pagos con doble confirmación aprobada.

## Distribución manual con evidencias

Como respaldo operativo, la distribución también puede ejecutarse de forma **manual**, dejando **evidencias** de cada paso:

1. Se identifica el pago confirmado (referencia de Wompi, sesión, tutor y monto a distribuir).
2. Se realiza la transferencia/distribución al tutor.
3. Se registra la **evidencia** (comprobante y datos de la operación) asociada al pago en el sistema.
4. El pago queda marcado como distribuido solo con la evidencia registrada; sin evidencia, sigue pendiente de distribución.

Esto permite auditar en cualquier momento qué se pagó, a quién, por qué sesión y con qué comprobante.

## Estados de un pago (resumen)

`pendiente` → `confirmado` (webhook + consulta a la API) → `distribuido` (Pagos a Terceros o distribución manual con evidencia). Un pago rechazado o no confirmado no habilita la sesión como pagada.

## Seguridad de la integración

- Las claves y secretos de Wompi viven solo como variables de entorno en el Oracle VPS, por nombre en [[Despliegue]] y nunca con valores en el repositorio o la wiki.
- Ver también [[Seguridad]] y el detalle de entidades en [[Modelo de datos]].

## Páginas relacionadas

- [[Home]] · [[Arquitectura]] · [[API]] · [[Modelo de datos]] · [[Flujo de trabajo]] · [[Despliegue]] · [[Seguridad]]
