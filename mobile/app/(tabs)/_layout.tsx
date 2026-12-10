import { Redirect, Tabs } from 'expo-router';
import { useAuth } from '../../src/auth/AuthContext';
import { Loading } from '../../src/ui/components';
import { colors } from '../../src/ui/theme';

/** Las pestañas solo existen con sesión iniciada. Sin sesión, se va al ingreso. */
export default function TabsLayout() {
  const { state } = useAuth();
  if (state.status === 'loading') return <Loading />;
  if (state.status === 'signed-out') return <Redirect href="/login" />;

  return (
    <Tabs
      screenOptions={{
        headerTintColor: colors.primary,
        headerStyle: { backgroundColor: colors.card },
        tabBarActiveTintColor: colors.primary,
      }}
    >
      <Tabs.Screen name="index" options={{ title: 'Tablero' }} />
      <Tabs.Screen name="tutors" options={{ title: 'Tutores' }} />
      <Tabs.Screen name="sessions" options={{ title: 'Mis tutorías' }} />
      <Tabs.Screen name="profile" options={{ title: 'Perfil' }} />
    </Tabs>
  );
}
