import { Redirect } from 'expo-router';
import { useAuth } from '../src/auth/AuthContext';
import { Loading } from '../src/ui/components';

/** Punto de entrada: manda a las pestañas si hay sesión, o al ingreso si no la hay. */
export default function Index() {
  const { state } = useAuth();
  if (state.status === 'loading') return <Loading />;
  return <Redirect href={state.status === 'signed-in' ? '/(tabs)' : '/login'} />;
}
