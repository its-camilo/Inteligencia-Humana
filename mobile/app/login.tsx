import { useState } from 'react';
import { StyleSheet, Text, View } from 'react-native';
import { Redirect } from 'expo-router';
import { GoogleSigninButton } from '@react-native-google-signin/google-signin';
import { messageOf } from '../src/api/ApiError';
import { useAuth } from '../src/auth/AuthContext';
import { Centered, ErrorText, Loading } from '../src/ui/components';
import { colors, spacing } from '../src/ui/theme';

export default function LoginScreen() {
  const { state, signIn } = useAuth();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  if (state.status === 'loading') return <Loading />;
  if (state.status === 'signed-in') return <Redirect href="/(tabs)" />;

  const onPress = async () => {
    setBusy(true);
    setError(null);
    try {
      await signIn();
    } catch (err) {
      setError(messageOf(err));
    } finally {
      setBusy(false);
    }
  };

  return (
    <Centered>
      <View style={styles.brand}>
        <Text style={styles.title}>Inteligencia Humana</Text>
        <Text style={styles.subtitle}>Tutorías entre estudiantes de la Universidad Nacional de Colombia</Text>
      </View>
      <GoogleSigninButton
        size={GoogleSigninButton.Size.Wide}
        color={GoogleSigninButton.Color.Dark}
        onPress={onPress}
        disabled={busy}
      />
      {error ? <ErrorText>{error}</ErrorText> : null}
      <Text style={styles.hint}>Usa tu cuenta institucional @unal.edu.co.</Text>
    </Centered>
  );
}

const styles = StyleSheet.create({
  brand: { alignItems: 'center', gap: spacing.sm, marginBottom: spacing.xl },
  title: { fontSize: 28, fontWeight: '700', color: colors.primary, textAlign: 'center' },
  subtitle: { fontSize: 15, color: colors.muted, textAlign: 'center' },
  hint: { fontSize: 13, color: colors.muted, textAlign: 'center' },
});
