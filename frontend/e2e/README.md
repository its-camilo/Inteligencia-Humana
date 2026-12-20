# Pruebas E2E (Playwright)

Suite de los flujos críticos de la plataforma, en un navegador real (Chromium) contra el front de
desarrollo y la API Django local con datos de `seed_demo`. Nunca apunta a producción.

Flujos cubiertos (`e2e/*.spec.ts`):

| Flujo | Archivo |
|---|---|
| Portada y cartelera cargan; la búsqueda filtra | `inicio-cartelera-tutores.spec.ts` |
| Lista de tutores y perfil de una tutora | `inicio-cartelera-tutores.spec.ts` |
| Publicar una oferta gratuita (tutora) | `publicar-y-cupo.spec.ts` |
| Tomar cupo en una tutoría gratuita (aprendiza) | `publicar-y-cupo.spec.ts` |
| Ver la sesión en Mis tutorías | `publicar-y-cupo.spec.ts` |
| Detalle de publicación y navegación principal | `detalle-navegacion.spec.ts` |

## Cómo se autentica (y por qué no con Google)

Las pruebas no usan Google. Ingresan por el formulario «Ingresar con mi correo» de `/ingresar`, que llama a
`POST /api/auth/email/`. Ese endpoint solo responde si el backend tiene `ALLOW_EMAIL_LOGIN` activo, y por
defecto eso pasa solo con `DEBUG`. El E2E lo activa en su propio servidor de API. Producción no lo tiene.

Motivos para no usar Google:

- Google exige una cuenta real `@unal.edu.co` y red hacia Google. La suite tendría que depender de una
  persona y de un servicio externo, y sería inestable en CI.
- Las cuentas de prueba son las de `seed_demo` (`demo.vrojas@unal.edu.co`, tutora;
  `demo.lbenitez@unal.edu.co`, aprendiza). Son ficticias y solo existen en la base temporal.

El front también tiene datos de ejemplo en el navegador (sin `VITE_API_URL`, guardados en `localStorage`). La
suite no los usa: quiere probar la API real, que es la que valida las reglas de negocio (cupos, BR-10) y guarda
el estado que se verifica en Mis tutorías.

## Qué levanta la suite

`playwright.config.ts` arranca dos servidores propios:

| Servicio | Puerto | Qué hace |
|---|---|---|
| API Django | `8010` | Base SQLite temporal en el directorio temporal del sistema (`inteligencia-humana-e2e.sqlite3`). Corre `migrate`, `flush` y `seed_demo` en cada corrida. |
| Front (Vite) | `4173` | Con `VITE_API_URL` apuntando a la API de prueba y `VITE_EMAIL_LOGIN=true`. |

Detalles que protegen tus datos:

- Los puertos son distintos de los de desarrollo (8000 y 5173), y `reuseExistingServer` está apagado. Si un
  puerto ya está ocupado, la suite falla en vez de correr contra otra base.
- La base no es `backend/db.sqlite3`: la ruta sale de la variable `SQLITE_PATH`.
- El entorno del backend quita `DATABASE_URL`. Si esa variable estuviera en tu shell, Django la usaría con
  prioridad sobre `DB_ENGINE` (y podría apuntar a la base de producción). Además quita las llaves de Wompi y
  el ID de Google.
- Las pruebas corren una por una (`workers: 1`) porque comparten la base.

## Correrlo en local

Requisitos: backend con su entorno (`backend/.venv` con `requirements.txt`) y dependencias del front.

```bash
cd frontend
npm install
npx playwright install chromium   # solo la primera vez
npm run test:e2e
```

Si tu intérprete de Python no está en `backend/.venv/bin/python` (por ejemplo, en Windows), indícalo:

```bash
E2E_PYTHON="C:\ruta\a\backend\.venv\Scripts\python.exe" npm run test:e2e
```

Para ver el último reporte con capturas y trazas en caso de error: `npx playwright show-report`.

## Correrlo en CI

El workflow `.github/workflows/e2e.yml` corre la suite en cada PR hacia `production` y se puede disparar a
mano (`workflow_dispatch`). Es un workflow aparte de `ci.yml`: no cambia los checks requeridos
(`Backend (Django)` y `Frontend (React)`). Si el reporte falla, se sube como artefacto `playwright-report`.

## Agregar un flujo

- Usa selectores por rol, nombre accesible o texto visible (`getByRole`, `getByLabel`), no clases CSS.
- Si el flujo cambia datos, busca la oferta o la persona por un nombre que siembre `seed_demo`, y deja que
  la siguiente corrida la regenere.
- No uses Google ni cuentas reales. Si necesitas otra persona, agrégala en `seed_demo`, no en la suite.
