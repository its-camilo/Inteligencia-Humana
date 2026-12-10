# API

Referencia de la API REST de Inteligencia Humana, construida con **Django REST Framework (DRF)** sobre Django y PostgreSQL, y consumida por el frontend React + TypeScript + Vite (ver [[Arquitectura]]).

## Convenciones generales

- **Formato:** JSON en peticiones y respuestas.
- **Recursos REST:** colecciones y elementos identificados por su id; verbos HTTP estándar (`GET`, `POST`, `PATCH`, `DELETE`) según el recurso.
- **Autenticación:** identidad institucional con **OAuth UNAL**; la autorización por rol (estudiante, tutor par, administración) se aplica en el backend en cada endpoint (ver [[Seguridad]]).
- **Errores:** respuestas de error de DRF con código HTTP acorde (400 validación, 401/403 autenticación/autorización, 404 no encontrado) y detalle por campo cuando aplica.
- **Paginación y filtros:** los listados admiten paginación y filtros por los campos relevantes de cada recurso (p. ej., materia, tutor, estado, fecha).
- El frontend accede a la API a través de una capa cliente única; ningún cliente habla directamente con PostgreSQL ni con Wompi/OpenRouter usando credenciales del servidor.

## Recursos por módulo

### `accounts` — cuentas y roles

- Perfil del usuario autenticado (datos institucionales y rol).
- Gestión del perfil de tutor par (información pública para estudiantes).

### `catalog` — catálogo académico

- Listado y detalle de materias/asignaturas.
- Oferta de tutorías por materia: qué tutores ofrecen qué materia.

### `tutoring` — tutorías y calendario

- Disponibilidad de los tutores y calendario de Tutorías.
- Reservas/sesiones: crear una reserva, consultar las propias (como estudiante o como tutor) y cancelar según las reglas del dominio.
- Una sesión solo queda pagada cuando `payments` confirma el pago.

### `payments` — pagos Wompi

- Creación del intento de pago de una sesión y datos para el checkout de Wompi.
- Consulta del estado de un pago propio (pendiente, confirmado, distribuido).
- **Webhook de Wompi** (endpoint público firmado, no de usuario): recibe eventos, verifica la firma y dispara la doble confirmación. Ver [[Pagos Wompi]].
- Registro de distribución y evidencias para la operación administrativa.

### `ai` — asistente IA

- Consulta al asistente basado en RAG: el backend recupera contexto y genera la respuesta con modelos vía OpenRouter; las claves nunca llegan al navegador.

### `notifications` — notificaciones

- Sin API pública de usuario: los recordatorios por Gmail se disparan desde eventos de `tutoring`/`payments` y desde los *timers* de [[Despliegue]].

## Reglas importantes para clientes

1. El regreso del checkout de Wompi **no** confirma el pago: el cliente debe consultar el estado del pago en la API hasta verlo confirmado (webhook + doble confirmación).
2. Los montos y estados válidos los define el servidor; el cliente no envía precios ni estados de pago.
3. Las respuestas pueden variar según el rol: un mismo recurso expone campos distintos a estudiante, tutor y administración.

## Páginas relacionadas

- [[Home]] · [[Arquitectura]] · [[Modelo de datos]] · [[Flujo de trabajo]] · [[Despliegue]] · [[Pagos Wompi]] · [[Seguridad]]
