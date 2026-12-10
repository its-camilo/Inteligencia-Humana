# Instalación paso a paso

Guía para dejar corriendo en tu computador el backend (Django), la base de datos (MySQL) y el frontend (React).
Tiempo aproximado: 30 minutos la primera vez.

Los comandos van en una terminal: **PowerShell** en Windows, **Terminal** en macOS o Linux.
Si un comando es distinto en Windows, aparece aparte.

---

## 0. Qué hay que instalar (una sola vez)

| Programa | Para qué | Dónde |
|---|---|---|
| Git | Descargar y subir el código | https://git-scm.com/downloads |
| Python 3.12 o superior | Correr Django | https://www.python.org/downloads/ (en Windows marca "Add python.exe to PATH") |
| Node.js 20.19 o superior (o 22.12+) | Correr React | https://nodejs.org (versión LTS) |
| Docker Desktop | Levantar MySQL sin instalarlo a mano | https://www.docker.com/products/docker-desktop/ |

Comprueba que quedaron instalados:

```bash
git --version
python --version
node --version
docker --version
```

> Si Docker no te funciona (por ejemplo en un computador sin permisos), puedes usar SQLite: ve al recuadro "Plan B" del paso 3.

---

## 1. Descargar el proyecto

```bash
git clone https://github.com/OscarSapiensunal/Inteligencia-Humana.git
cd Inteligencia-Humana
```

Trabaja siempre en una rama propia, nunca directo en `main`:

```bash
git checkout -b feature/mi-cambio
```

---

## 2. Levantar la base de datos (MySQL en Docker)

Abre Docker Desktop y espera a que diga "Engine running". Luego:

```bash
cd backend
docker compose up -d
```

Esto crea dos contenedores:

- **db**: MySQL 8.4 en el puerto 3306, con la base `inteligencia_humana`, usuario `ih` y contraseña `ih-local-123` (solo para tu máquina).
- **adminer**: un visor web de la base de datos en http://localhost:8080. Para entrar usa Sistema `MySQL`, Servidor `db`, Usuario `ih`, Contraseña `ih-local-123` y Base de datos `inteligencia_humana`.

Para ver si MySQL ya está listo (debe decir `healthy`):

```bash
docker compose ps
```

Las tablas todavía no existen: las crea Django en el paso 3.

---

## 3. Backend (Django)

Sigue dentro de la carpeta `backend`.

**3.1 Crear el entorno virtual** (una "caja" con las librerías de Python del proyecto):

```bash
python -m venv .venv
```

Actívalo. Lo tienes que hacer cada vez que abras una terminal nueva.

macOS / Linux:

```bash
source .venv/bin/activate
```

Windows (PowerShell):

```powershell
.venv\Scripts\Activate.ps1
```

> Si PowerShell dice que no se permiten scripts, ejecuta una vez `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` y vuelve a intentar.

**3.2 Instalar dependencias:**

```bash
pip install -r requirements.txt
```

**3.3 Configuración.** Copia el archivo de ejemplo; los valores ya sirven para desarrollo.

macOS / Linux:

```bash
cp .env.example .env
```

Windows:

```powershell
copy .env.example .env
```

> **Plan B sin Docker:** en `.env` cambia `DB_ENGINE=mysql` por `DB_ENGINE=sqlite`. Django usará un archivo `db.sqlite3` y no necesitas MySQL.

**3.4 Crear las tablas.** Las migraciones son los archivos `*/migrations/*.py`, que describen las tablas en Python:

```bash
python manage.py migrate
```

**3.5 Cargar datos de ejemplo** (materias, 40 cuentas `demo.*@unal.edu.co` y 80 publicaciones de ejemplo con tutorías, reseñas y pagos):

```bash
python manage.py seed_demo
```

**3.6 Crear tu usuario administrador** (para entrar a http://localhost:8000/admin):

```bash
python manage.py createsuperuser
```

**3.7 Correr el servidor:**

```bash
python manage.py runserver
```

Para comprobarlo, abre http://localhost:8000/api/posts/ y deberías ver las publicaciones en JSON. Deja esta terminal abierta.

**3.8 Pruebas automáticas** (reglas BR-04 a BR-10, registro y solicitud directa):

```bash
python manage.py test
```

---

## 4. Frontend (React)

Abre **otra** terminal en la raíz del proyecto:

```bash
cd frontend
npm install
```

Crea el archivo `frontend/.env.local` con este contenido:

```
VITE_API_URL=http://localhost:8000/api
VITE_EMAIL_LOGIN=true
```

Arranca:

```bash
npm run dev
```

Abre http://localhost:5173 y entra en **Ingresar → Ingresar con mi correo**:

- Con `demo.jcastano@unal.edu.co` entras como tutor de cálculo (cuenta de ejemplo).
- Con cualquier otro correo `@unal.edu.co` te lleva a crear una cuenta nueva.

> `VITE_EMAIL_LOGIN` solo es para desarrollo: no verifica que el correo sea tuyo. En producción se usa el botón de Google (`GOOGLE_CLIENT_ID` en el backend y `VITE_GOOGLE_CLIENT_ID` en el front).

Sin `.env.local`, el front usa datos de ejemplo guardados en el navegador y no necesita backend.

---

## 5. Subir tus cambios

```bash
git status
```

Revisa que no aparezcan `.env`, `.venv` ni `node_modules`; ya están en `.gitignore`.

```bash
git add .
git commit -m "Explica en una línea qué cambiaste"
git push -u origin feature/mi-cambio
```

Luego, en GitHub, abre un **Pull Request** de tu rama hacia `main` y pide revisión a alguien del equipo.

Para traer lo que otros ya subieron a `main`:

```bash
git checkout main
git pull
git checkout feature/mi-cambio
git merge main
```

---

## 5b. Recibir cambios en un archivo `.bundle` y subirlos tú

Cuando alguien te entrega cambios como archivo `.bundle` (por ejemplo, trabajo hecho con Claude sin acceso a tu GitHub), los commits vienen completos, con imágenes y documentos.

1. Configura Git una sola vez, con el mismo correo de tu cuenta de GitHub:

```bash
git config --global user.name "Tu Nombre"
```

```bash
git config --global user.email "tu-correo-de-github@ejemplo.com"
```

2. Entra a tu copia del repositorio y actualiza `main`:

```bash
git checkout main
```

```bash
git pull
```

3. Trae los commits del archivo. Escribe `git fetch `, arrastra el `.bundle` a la terminal para que se pegue su ruta y completa el resto:

```bash
git fetch RUTA/inteligencia-humana.bundle claude/loving-wozniak-qmegsp:avance-release-1
```

4. Cámbiate a la rama y revisa:

```bash
git checkout avance-release-1
```

```bash
git log --oneline -3
```

5. Súbela con tu cuenta. La primera vez se abre el navegador para iniciar sesión en GitHub.

```bash
git push -u origin avance-release-1
```

6. En github.com aparece **Compare & pull request**. Crea el Pull Request, revisa "Files changed" y pulsa **Merge pull request** cuando estés de acuerdo.

| Mensaje | Qué hacer |
|---|---|
| `fatal: not a git repository` | No estás dentro de la carpeta del repositorio: entra con `cd`. |
| La rama ya existe | Usa otro nombre al final del fetch, por ejemplo `:avance-release-1b`. |
| `does not look like a v2 or v3 bundle file` | La ruta quedó mal escrita: vuelve a arrastrar el archivo. |
| `403` al hacer push | Iniciaste sesión con otra cuenta. En Windows: Administrador de credenciales → borra la de `github.com` y repite el push. |

Sin comandos: con GitHub Desktop, crea una rama, copia encima los archivos del `.zip`, haz Commit y luego Push origin. Así todo queda como un solo commit tuyo.

---

## 6. Si cambias un modelo (una tabla)

1. Edita el archivo `models.py` de la app (`accounts`, `catalog` o `tutoring`).
2. Genera la migración:

```bash
python manage.py makemigrations
```

3. Aplícala:

```bash
python manage.py migrate
```

4. Sube también el archivo nuevo de `migrations/`: así tus compañeros obtienen el mismo cambio con `migrate`.

---

## 7. Problemas comunes

| Mensaje | Qué hacer |
|---|---|
| `Can't connect to MySQL server on '127.0.0.1'` | MySQL no está arriba: `docker compose up -d` y espera `healthy`. |
| `port is already allocated` (3306) | Ya tienes otro MySQL instalado. Apágalo, o cambia en `docker-compose.yml` a `"3307:3306"` y en `.env` `DB_PORT=3307`. |
| `ModuleNotFoundError: No module named 'django'` | No activaste el entorno virtual (paso 3.1). |
| En el navegador: `CORS` o `Failed to fetch` | El backend no está corriendo, o el front no usa el puerto 5173 (revisa `CORS_ALLOWED_ORIGINS` en `.env`). |
| Quiero empezar de cero | `docker compose down -v` borra la base. Después repite `migrate` y `seed_demo`. |

---

## Mapa rápido del backend

```
backend/
  config/      settings.py (lee .env), urls.py, errors.py (formato de errores {code, detail})
  accounts/    Cuenta, perfil de tutor, disponibilidad, ingreso y registro
  catalog/     Áreas y materias (fixtures/catalog.json)
  tutoring/    Publicaciones, postulaciones, tutorías
               services.py → las reglas de negocio (BR-03 a BR-10)
               tests.py    → pruebas de esas reglas
               demo_data.py, management/commands/seed_demo.py y _demo_scenarios.py → datos de ejemplo
```

Rutas principales (todas bajo `/api/`):

| Método y ruta | Qué hace |
|---|---|
| `POST auth/email/`, `POST auth/google/` | Ingresar (tokens JWT o pedir registro) |
| `POST accounts/register/` | Crear cuenta con consentimiento |
| `GET, PATCH accounts/me/`, `PUT accounts/me/tutor-profile/` | Mi cuenta y mi perfil de tutor |
| `GET tutors/`, `GET accounts/<id>/` | Buscar tutores y ver su perfil |
| `GET, POST posts/` | Cartelera y publicar |
| `POST posts/<id>/responses/`, `POST responses/<id>/accept/` | Postularse y elegir |
| `POST tutors/<id>/requests/`, `GET requests/incoming/`, `POST posts/<id>/answer/` | Solicitud directa |
| `GET sessions/mine/`, `POST sessions/<id>/cancel/` | Agenda |
