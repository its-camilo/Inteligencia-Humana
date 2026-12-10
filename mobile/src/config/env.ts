const DEFAULT_API_URL = 'https://api.129.213.100.174.sslip.io/api';

function trimSlash(url: string): string {
  return url.replace(/\/+$/, '');
}

const apiUrl = trimSlash(process.env.EXPO_PUBLIC_API_URL || DEFAULT_API_URL);

if (!apiUrl.startsWith('https://') && !__DEV__) {
  throw new Error('EXPO_PUBLIC_API_URL debe usar https en la versión que se distribuye.');
}

export const env = {
  apiUrl,
  /** ID de cliente web de Google. Sin él no hay ingreso con Google. */
  googleWebClientId: process.env.EXPO_PUBLIC_GOOGLE_WEB_CLIENT_ID ?? '',
} as const;
