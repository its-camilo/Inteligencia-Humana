import * as SecureStore from 'expo-secure-store';

const ACCESS_KEY = 'ih-access';
const REFRESH_KEY = 'ih-refresh';

/** Tokens JWT guardados en el almacén seguro del sistema (Keystore en Android). */
export const tokenStore = {
  async read(): Promise<{ access: string | null; refresh: string | null }> {
    const [access, refresh] = await Promise.all([
      SecureStore.getItemAsync(ACCESS_KEY),
      SecureStore.getItemAsync(REFRESH_KEY),
    ]);
    return { access, refresh };
  },

  async save(access: string, refresh?: string): Promise<void> {
    await SecureStore.setItemAsync(ACCESS_KEY, access);
    if (refresh) await SecureStore.setItemAsync(REFRESH_KEY, refresh);
  },

  async clear(): Promise<void> {
    await Promise.all([
      SecureStore.deleteItemAsync(ACCESS_KEY),
      SecureStore.deleteItemAsync(REFRESH_KEY),
    ]);
  },
};
