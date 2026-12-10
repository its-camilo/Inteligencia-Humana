import {
  GoogleSignin,
  isErrorWithCode,
  isSuccessResponse,
  statusCodes,
} from '@react-native-google-signin/google-signin';
import { ApiError } from '../api/ApiError';
import { env } from '../config/env';

let configured = false;

function configureOnce(): void {
  if (configured) return;
  if (!env.googleWebClientId) {
    throw new ApiError(
      'MISSING_CLIENT_ID',
      'Falta EXPO_PUBLIC_GOOGLE_WEB_CLIENT_ID en mobile/.env. Revisa mobile/README.md.',
    );
  }
  // hostedDomain solo filtra el selector de cuentas. El backend vuelve a exigir @unal.edu.co.
  GoogleSignin.configure({ webClientId: env.googleWebClientId, hostedDomain: 'unal.edu.co' });
  configured = true;
}

/**
 * Abre el selector de cuentas de Google en Android y devuelve el ID token.
 * Devuelve null si la persona cancela. Lanza ApiError con un mensaje para mostrar en otros casos.
 */
export async function requestGoogleIdToken(): Promise<string | null> {
  configureOnce();
  try {
    await GoogleSignin.hasPlayServices();
    const response = await GoogleSignin.signIn();
    if (!isSuccessResponse(response)) return null;
    const idToken = response.data.idToken;
    if (!idToken) {
      throw new ApiError('NO_ID_TOKEN', 'Google no devolvió el token de ingreso. Intenta de nuevo.');
    }
    return idToken;
  } catch (err) {
    if (err instanceof ApiError) throw err;
    if (isErrorWithCode(err)) {
      if (err.code === statusCodes.SIGN_IN_CANCELLED) return null;
      if (err.code === statusCodes.PLAY_SERVICES_NOT_AVAILABLE) {
        throw new ApiError('PLAY_SERVICES', 'Actualiza Google Play Services para iniciar sesión.');
      }
      if (err.code === statusCodes.IN_PROGRESS) {
        throw new ApiError('IN_PROGRESS', 'Ya hay un ingreso en curso. Espera un momento.');
      }
    }
    throw new ApiError('GOOGLE_FAILED', 'No pudimos iniciar sesión con Google. Intenta de nuevo.');
  }
}

/** Cierra la sesión de Google en el dispositivo. No falla si ya estaba cerrada. */
export async function signOutOfGoogle(): Promise<void> {
  try {
    configureOnce();
    await GoogleSignin.signOut();
  } catch {
    // Sin sesión de Google activa no hay nada que cerrar.
  }
}
