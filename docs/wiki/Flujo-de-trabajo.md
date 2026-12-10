# Flujo de trabajo

Cómo trabaja el equipo **G2 Reboco** en el repositorio de Inteligencia Humana: ramas, integración y entrega continua, revisión de código y propiedad de archivos.

## Ramas

El flujo de ramas del proyecto es:

`feature/*` → `develop` → `production`

| Rama | Uso |
| --- | --- |
| `feature/*` | Una rama por funcionalidad o corrección. El nombre describe brevemente el trabajo (p. ej., `feature/pagos-wompi`). |
| `develop` | Integración del trabajo del equipo: aquí se revisa y se prueba el conjunto antes de producción. |
| `production` | Versión desplegada: frontend en Vercel y backend en el Oracle VPS (ver [[Despliegue]]). |

Reglas:

- Ningún cambio llega a `production` sin pasar por `develop`.
- Las ramas `feature/*` se integran a `develop` mediante pull request, nunca con *push* directo a `develop` o `production`.
- Una rama `feature/*` debe ser pequeña y revisable; si crece, se divide.

## CI/CD

- **CI (integración continua):** cada pull request y cada *push* a las ramas de integración ejecuta las verificaciones automáticas del repositorio (pruebas y comprobaciones de calidad de frontend y backend). Un PR con CI en rojo no se integra.
- **Análisis de seguridad en CI:** CodeQL y Dependabot vigilan el código y las dependencias (ver [[Seguridad]]).
- **CD (entrega continua):** lo que llega a `production` se despliega: el frontend (React + TypeScript + Vite) en **Vercel** y el backend (Django + DRF) en el **Oracle VPS** con Podman detrás de Caddy. Detalle en [[Despliegue]].

## Revisión *thermo-nuclear*

La revisión de código del proyecto sigue el criterio *thermo-nuclear*: una revisión exhaustiva y sin concesiones antes de integrar, orientada a cazar defectos antes de que lleguen a `develop`/`production`. En la práctica:

- El PR se revisa línea a línea: corrección, casos borde, manejo de errores y efectos sobre otros módulos (`accounts`, `catalog`, `tutoring`, `payments`, `ai`, `notifications`).
- Se cuestionan supuestos: estados imposibles, dobles confirmaciones (p. ej., webhooks repetidos de Wompi), condiciones de carrera en reservas y pagos, y fugas de secretos.
- Los hallazgos se corrigen en la misma rama `feature/*` y se vuelven a verificar; no se integra con observaciones abiertas sin resolver o justificar.
- La revisión *thermo-nuclear* complementa a la CI: la CI verifica lo automatizable y la revisión verifica el criterio.

## Propiedad de archivos (code ownership)

- Cada área del repositorio tiene responsables (*owners*) definidos: quien conoce un módulo revisa los cambios que lo tocan.
- Los cambios en módulos sensibles —`payments`, `accounts` (OAuth UNAL y roles) y la configuración de despliegue— requieren revisión de su responsable antes de integrarse.
- La propiedad se refleja en la configuración de *code owners* del repositorio, de modo que GitHub solicita automáticamente la revisión correspondiente en cada PR.
- Si un cambio toca archivos de varios responsables, todos deben dar su visto bueno.

## Resumen del proceso

1. Crear una rama `feature/*` desde `develop`.
2. Desarrollar y probar el cambio en esa rama.
3. Abrir PR hacia `develop`: CI en verde, revisión *thermo-nuclear* y aprobación de los *owners* de los archivos tocados.
4. Integrar en `develop` y validar el conjunto.
5. Pasar el código validado de `develop` a `production`.
6. Despliegue automático: Vercel (frontend) y Oracle VPS (backend).

## Páginas relacionadas

- [[Home]] · [[Arquitectura]] · [[API]] · [[Modelo de datos]] · [[Despliegue]] · [[Pagos Wompi]] · [[Seguridad]]
