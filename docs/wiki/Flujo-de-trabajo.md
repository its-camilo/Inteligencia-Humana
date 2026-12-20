# Flujo de trabajo

Cómo trabaja el equipo **G2 Reboco** en el repositorio de Inteligencia Humana: ramas, integración y entrega continua, revisión de código y propiedad de archivos.

## Ramas

El flujo vigente es directo hacia `production`:

`feature/<integrante>-<tema>` → pull request → `production`

| Rama | Uso |
| --- | --- |
| `feature/<integrante>-<tema>` | Una rama por funcionalidad o corrección, creada desde `production`. Ejemplo: `feature/camilo-solicitudes-directas`. |
| `production` | Versión desplegada: frontend en Vercel y backend en el VPS con Docker Compose (ver [[Despliegue]]). Es el destino de todos los pull requests. |

Reglas:

- Ningún cambio llega a `production` sin pull request y con CI en verde.
- Nunca se hacen commits directos en `production`.
- Una rama `feature/*` debe ser pequeña y revisable; si crece, se divide.

El flujo completo está en `CONTRIBUTING.md` del repositorio.

## CI/CD

- **CI (integración continua):** cada pull request hacia `production` ejecuta los jobs `Backend (Django)` y `Frontend (React)`. Un PR con CI en rojo no se integra.
- **Revisiones por etiquetas:** si el PR toca código de `backend/`, `frontend/`, `mobile/` o `mcp_server/`, el workflow `thermo-review.yml` exige las etiquetas `thermo-review-ok`, `frontend-ui-review-ok` y `performance-review-ok`.
- **Análisis de seguridad en CI:** CodeQL y Dependabot vigilan el código y las dependencias (ver [[Seguridad]]).
- **CD (entrega continua):** lo que llega a `production` se despliega. El frontend (React + TypeScript + Vite) se publica en **Vercel**. El backend (Django + DRF) se actualiza a mano en el **VPS** con Docker Compose y Caddy. Detalle en [[Despliegue]].

## Revisión *thermo-nuclear*

La revisión de código del proyecto sigue el criterio *thermo-nuclear*: una revisión exhaustiva y sin concesiones antes de integrar, orientada a cazar defectos antes de que lleguen a `production`. En la práctica:

- El PR se revisa línea a línea: corrección, casos borde, manejo de errores y efectos sobre otros módulos (`accounts`, `catalog`, `tutoring`, `payments`, `ai`, `notifications`).
- Se cuestionan supuestos: estados imposibles, dobles confirmaciones (p. ej., webhooks repetidos de Wompi), condiciones de carrera en reservas y pagos, y fugas de secretos.
- Los hallazgos se corrigen en la misma rama `feature/*` y se vuelven a verificar; no se integra con observaciones abiertas sin resolver o justificar.
- La revisión *thermo-nuclear* complementa a la CI: la CI verifica lo automatizable y la revisión verifica el criterio.

## Propiedad de archivos (code ownership)

- Cada área del repositorio tiene responsables (*owners*) definidos en `AGENTS.md`: quien conoce un módulo revisa los cambios que lo tocan.
- Los cambios en módulos sensibles —`payments`, `accounts` (OAuth UNAL y roles) y la configuración de despliegue— requieren revisión de su responsable antes de integrarse.
- Si un cambio toca archivos de varios responsables, todos deben dar su visto bueno.

## Resumen del proceso

1. Actualizar `production` y crear la rama `feature/<integrante>-<tema>` desde ella.
2. Desarrollar y probar el cambio en esa rama.
3. Abrir PR hacia `production`: CI en verde, etiquetas de revisión y aprobación de los *owners* de los archivos tocados.
4. Mezclar con **merge commit**.
5. Despliegue: Vercel (frontend) desde `production`; backend actualizado a mano en el VPS.

## Páginas relacionadas

- [[Home]] · [[Arquitectura]] · [[API]] · [[Modelo de datos]] · [[Despliegue]] · [[Pagos Wompi]] · [[Seguridad]]
