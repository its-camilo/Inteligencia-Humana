import { ScrollView, StyleSheet, Text, View } from 'react-native';
import { useAuth } from '../../src/auth/AuthContext';
import { Card, PrimaryButton, Row } from '../../src/ui/components';
import { formatRating } from '../../src/lib/format';
import { colors, spacing } from '../../src/ui/theme';

export default function ProfileScreen() {
  const { state, signOut } = useAuth();
  if (state.status !== 'signed-in') return null;
  const { account } = state;

  return (
    <ScrollView contentContainerStyle={styles.content}>
      <Card>
        <Text style={styles.name}>{account.fullName}</Text>
        <Text style={styles.meta}>{account.institutionalEmail}</Text>
      </Card>
      <Card>
        <Row label="Facultad" value={account.faculty || 'Sin dato'} />
        <Row label="Programa" value={account.program || 'Sin dato'} />
        <Row label="Semestre" value={account.semester ? String(account.semester) : 'Sin dato'} />
        <Row label="Rol activo" value={account.activeRole === 'TUTOR' ? 'Tutor' : 'Estudiante'} />
        <Row label="Tutorías realizadas" value={String(account.completedTutorings)} />
        <Row label="Calificación" value={formatRating(account.ratingAvg, account.ratingCount)} />
      </Card>
      <View style={styles.actions}>
        <PrimaryButton label="Cerrar sesión" onPress={() => void signOut()} />
      </View>
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  content: { padding: spacing.lg, gap: spacing.md, backgroundColor: colors.background },
  name: { color: colors.text, fontSize: 19, fontWeight: '700' },
  meta: { color: colors.muted, fontSize: 14 },
  actions: { marginTop: spacing.md },
});
