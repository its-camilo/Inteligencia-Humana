# Arquitectura

Inteligencia Humana es una plataforma de tutorías entre pares de la UNAL, desarrollada por el equipo **G2 Reboco**. Es un sistema web de dos aplicaciones desacopladas —frontend SPA y API REST— con PostgreSQL como única fuente de verdad e integraciones externas de pagos, correo e IA.

```text
Usuario (navegador)
        |
        v
Frontend React + TypeScript + Vite        (Vercel)
        |
        v  API REST (DRF)
Backend Django + DRF                      (Oracle VPS, Podman, detrás de Caddy)
        |
        +--> PostgreSQL
        +--> Wompi (checkout, webhook, Pagos a Terceros)
        +--> Gmail (recordatorios)
        +--> OpenRouter (asistente IA con RAG)
        +--> OAuth UNAL (autenticación)
```

## Módulos del backend (Django)

El backend se organiza en apps de Django con responsabilidades separadas:

| Módulo | Responsabilidad |
| --- | --- |
| `accounts` | Usuarios, autenticación con OAuth UNAL, roles (estudiante, tutor par, administración) y perfiles. |
| `catalog` | Catálogo académico: materias/asignaturas y oferta de tutorías por materia. |
| `tutoring` | Núcleo del dominio: disponibilidad de tutores, calendario de Tutorías, reservas y sesiones. |
| `payments` | Integración con Wompi: checkout, webhook de confirmación, doble confirmación, distribución a tutores (Pagos a Terceros) y registro de evidencias. Ver [[Pagos Wompi]]. |
| `ai` | Asistente IA basado en RAG: recuperación de contexto y generación con modelos vía OpenRouter. |
| `notifications` | Notificaciones y recordatorios por correo mediante Gmail (p. ej., recordatorio de una sesión próxima). |

Reglas de dependencia entre módulos:

- `tutoring` depende de `accounts` (quién reserva y quién tutora) y de `catalog` (qué materia se tutora).
- `payments` depende de `tutoring` (la sesión que se paga) y no al revés: una reserva no se confirma como pagada sin el estado que reporta `payments`.
- `notifications` reacciona a eventos de `tutoring` y `payments`; no contiene lógica de negocio propia.
- `ai` es un módulo de apoyo: no escribe estado del dominio de tutorías ni de pagos.

## Capas del frontend (React + TypeScript + Vite)

- **Presentación:** componentes y páginas de la interfaz para estudiantes y tutores pares.
- **Estado y datos:** estado de la aplicación y consumo de la API REST de DRF; el frontend no accede nunca directamente a PostgreSQL ni a los servicios externos con credenciales.
- **Servicios/API client:** capa única de llamadas HTTP a la API, con manejo centralizado de autenticación y errores.
- **Tipos compartidos:** tipos TypeScript que reflejan los recursos de la API (ver [[API]]).

El frontend se compila con Vite y se despliega en Vercel (ver [[Despliegue]]).

## Modelo de datos (resumen)

PostgreSQL almacena, entre otras, las entidades de usuarios y roles, materias del catálogo, disponibilidad y sesiones de tutoría, pagos y su distribución, y notificaciones enviadas. El detalle de entidades, relaciones y reglas de integridad está en [[Modelo de datos]].

## Decisiones de arquitectura

1. **Frontend y backend desacoplados:** SPA en Vercel y API en el Oracle VPS; cada uno escala y se despliega por separado, y la API queda reutilizable por otros clientes.
2. **Monolito modular en Django:** un solo despliegue del backend, con módulos (`accounts`, `catalog`, `tutoring`, `payments`, `ai`, `notifications`) de responsabilidades claras, en vez de microservicios.
3. **PostgreSQL como única fuente de verdad:** reservas, pagos y distribuciones se confirman contra la base de datos; ningún estado crítico vive solo en el navegador.
4. **Pagos delegados a Wompi:** la plataforma no procesa ni almacena datos de tarjetas; la confirmación llega por webhook con doble confirmación (ver [[Pagos Wompi]]).
5. **IA como servicio externo:** el asistente usa RAG con modelos de OpenRouter, sin alojar modelos propios.
6. **Contenedores con Podman y proxy Caddy en el VPS:** despliegue reproducible del backend y terminación HTTPS en Caddy (ver [[Despliegue]]).
7. **Autenticación institucional:** OAuth UNAL para identidad y roles; el admin de Django es solo local/administrativo (ver [[Seguridad]]).

## Páginas relacionadas

- [[Home]] · [[API]] · [[Modelo de datos]] · [[Flujo de trabajo]] · [[Despliegue]] · [[Pagos Wompi]] · [[Seguridad]]
