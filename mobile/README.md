# Inteligencia Humana · App móvil (Android)

App Expo (SDK 54, React Native 0.81, Expo Router) del proyecto de tutorías UNAL.
Paquete Android: `co.edu.unal.inteligenciahumana`. Se conecta a la API de producción:
`https://api.129.213.100.174.sslip.io/api`.

## Estado

Hecho:

- Proyecto Expo con rutas, paquete Android y TypeScript estricto.
- Cliente de la API: convierte snake_case y camelCase, guarda los tokens en el almacén seguro del
  dispositivo, renueva el access token y avisa cuando la sesión vence.
- Ingreso con Google en Android (`@react-native-google-signin/google-signin`).
- Pantallas base: ingreso, Tablero (publicaciones), Tutores, Mis tutorías y Perfil con cerrar sesión.
- `npm run typecheck`, `npm run lint` y el bundle de Android (`npx expo export --platform android`) pasan.

Pendiente:

- Cuentas nuevas: el backend pide completar el registro. La app muestra un aviso y el registro
  hay que hacerlo desde la web. Falta el formulario de registro en la app.
- Acciones de tutoría (publicar, postular, aceptar, agendar, chat, reseñas): no están.
- Login real en un teléfono: no se ha probado. Depende del cliente OAuth Android (paso 2 abajo).
- iOS: no está configurado. Sin Firebase, el plugin de Google exige `iosUrlScheme`.
- Íconos y pantalla de inicio: son los de la plantilla de Expo.

## Requisitos

- Node 20.19 o superior (o 22.12 o superior).
- Para compilar en tu equipo: JDK 17 y Android Studio con su SDK. O bien una cuenta de Expo para compilar con EAS.
- Un teléfono Android con depuración USB, o un emulador.

## Configuración

```bash
cd mobile
npm install
cp .env.example .env
```

El archivo `.env` no se sube al repo. Trae la URL de la API de producción y el ID de cliente web de Google.
Ambos valores son públicos: no pongas secretos aquí.

## Ingreso con Google en Android

Expo Go no sirve para esto, porque Google Sign-In usa código nativo. Hay que usar un development build (paso 3).

1. **Cliente OAuth de Android.** En Google Cloud Console, en el mismo proyecto que la web, crea un
   cliente OAuth de tipo **Android** con el paquete `co.edu.unal.inteligenciahumana` y el SHA-1 de la firma.
2. **SHA-1.** Para desarrollo local, usa la llave de depuración:
   ```bash
   keytool -list -v -keystore ~/.android/debug.keystore -alias androiddebugkey -storepass android -keypass android
   ```
   Para builds de EAS, consíguelo con `npx eas credentials`. En Windows, la ruta es `%USERPROFILE%\.android\debug.keystore`.
3. **Backend.** No hay que tocarlo. El ID token que emite Google tiene como audiencia el ID de cliente *web*,
   que ya está en `GOOGLE_CLIENT_ID` del `render.yaml`. Si cambias ese ID, actualiza la variable en Render.
4. **Política de la UNAL.** Si Google muestra "Acceso bloqueado", la app necesita autorización de la DNTIC
   (ver `frontend/README.md`).

## Correr la app

La app necesita un development build. Elige una de estas dos rutas.

Compilar en tu equipo (el teléfono conectado por USB o un emulador):

```bash
npx expo run:android
```

Compilar con EAS (en la nube, requiere cuenta de Expo). Luego instala el build que te da EAS:

```bash
npx eas build --profile development --platform android
npx expo start --dev-client
```

## Compilar para entregar

Estos perfiles están en `eas.json`. Aún no se han ejecutado.

```bash
npx eas build --profile preview --platform android      # APK para pruebas internas
npx eas build --profile production --platform android   # AAB para Google Play
```

## Comandos

```bash
npm run typecheck   # tsc --noEmit
npm run lint        # expo lint
```

## Estructura

```
app/                 Rutas (Expo Router)
  _layout.tsx        Proveedor de sesión y pila de navegación
  index.tsx          Redirige según haya sesión
  login.tsx          Ingreso con Google
  (tabs)/            Pestañas, solo con sesión iniciada
src/
  api/               Cliente HTTP, tokens seguros, endpoints y tipos de la API
  auth/              Contexto de sesión y ingreso con Google
  config/env.ts      Variables EXPO_PUBLIC_*
  hooks/useLoad.ts   Carga de datos con reintento
  lib/format.ts      Formato de pesos, fechas y etiquetas
  ui/                Componentes y colores
```

## Reglas del repo

- `mobile/` pertenece a Sergio (ver `AGENTS.md`). Los cambios entran a `develop` por PR.
- Antes de pasar código de `develop` a `mobile/ios` o `mobile/android`, corre la revisión thermo-nuclear
  que pide `AGENTS.md`. Sin la etiqueta `thermo-review-ok`, el PR no se puede mergear.
