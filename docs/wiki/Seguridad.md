# Seguridad

Controles y prácticas de seguridad de Inteligencia Humana, la plataforma de tutorías entre pares de la UNAL del equipo **G2 Reboco**.

## Autenticación: OAuth UNAL

- La identidad de los usuarios se valida con **OAuth UNAL** (módulo `accounts`): la plataforma no crea ni almacena contraseñas propias de estudiantes y tutores.
- Solo cuentas institucionales UNAL pueden autenticarse, lo que acota la comunidad a la universidad.
- Las credenciales del cliente OAuth viven como variables de entorno en el Oracle VPS (nombres en [[Despliegue]], nunca valores en el repositorio o la wiki).

## Roles y autorización

| Rol | Alcance |
| --- | --- |
| Estudiante | Buscar tutores/materias, reservar sesiones, pagar con Wompi y ver sus propias tutorías y pagos. |
| Tutor par | Publicar disponibilidad y oferta de tutorías, ver sus sesiones y el estado de su distribución de pagos. |
| Administración | Operación de la plataforma: revisión de pagos/distribuciones y gestión de datos. |

- La autorización se aplica en el backend (DRF), no solo ocultando opciones en el frontend: cada recurso verifica rol y propiedad (p. ej., un estudiante no puede ver ni modificar reservas o pagos de otro).
- Los endpoints sensibles (pagos, distribución, administración) exigen el rol correspondiente.

## Admin local

- El **admin de Django** se usa como herramienta **local/administrativa** del equipo, no como interfaz pública para usuarios.
- El acceso administrativo a producción se limita a quienes lo necesitan; PostgreSQL no se expone públicamente a Internet (ver [[Despliegue]]).

## Secretos y credenciales

- Nunca publicar en el repositorio ni en esta wiki claves, contraseñas ni tokens; en [[Despliegue]] se documentan solo los **nombres** de las variables de entorno.
- Credenciales de **Wompi**, **Gmail**, **OpenRouter** y **OAuth UNAL** viven como variables de entorno: Vercel para lo público del frontend y el Oracle VPS para el backend.
- Si una credencial se expone, se rota de inmediato.
- El webhook de Wompi verifica la firma del evento y exige doble confirmación antes de marcar un pago como confirmado (ver [[Pagos Wompi]]).

## Pagos y datos personales

- Los pagos se procesan en **Wompi** (checkout, webhook, Pagos a Terceros); la plataforma no almacena datos de tarjetas.
- Los datos personales de estudiantes y tutores en PostgreSQL se protegen limitando el acceso por rol y a producción.

## Dependencias y análisis de código

- **Dependabot:** vigila las dependencias del frontend (React + TypeScript + Vite) y del backend (Django + DRF) y propone actualizaciones cuando aparecen vulnerabilidades o versiones nuevas; esas actualizaciones entran por el flujo `feature/*` → `develop` → `production` (ver [[Flujo de trabajo]]).
- **CodeQL:** análisis estático de seguridad del código en GitHub, integrado al CI, para detectar patrones vulnerables antes de integrar.
- Los hallazgos de Dependabot y CodeQL se atienden como trabajo normal del repositorio, con revisión *thermo-nuclear* en el PR.

## Páginas relacionadas

- [[Home]] · [[Arquitectura]] · [[API]] · [[Modelo de datos]] · [[Flujo de trabajo]] · [[Despliegue]] · [[Pagos Wompi]]
