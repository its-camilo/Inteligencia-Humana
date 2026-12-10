import { Text, StyleSheet } from 'react-native';
import { listMySessions } from '../../src/api/endpoints';
import type { SessionView } from '../../src/api/types';
import { useLoad } from '../../src/hooks/useLoad';
import { formatDateTime, sessionStatusLabel } from '../../src/lib/format';
import { Card, ListView } from '../../src/ui/components';
import { colors } from '../../src/ui/theme';

const roleLabel = { TUTOR: 'Tutor', LEARNER: 'Estudiante' } as const;

export default function SessionsScreen() {
  const { data, error, loading, reload } = useLoad(listMySessions);

  return (
    <ListView<SessionView>
      items={data}
      loading={loading}
      error={error}
      onReload={reload}
      emptyText="Aún no tienes tutorías."
      keyOf={(session) => String(session.id)}
      renderItem={(session) => (
        <Card>
          <Text style={styles.title}>{session.post.title}</Text>
          <Text style={styles.meta}>
            {formatDateTime(session.post.startsAt)} · {sessionStatusLabel[session.status]}
          </Text>
          <Text style={styles.meta}>
            Tu rol: {roleLabel[session.myRole]}
            {session.counterparts.length > 0
              ? ` · Con: ${session.counterparts.map((c) => c.fullName).join(', ')}`
              : ''}
          </Text>
        </Card>
      )}
    />
  );
}

const styles = StyleSheet.create({
  title: { color: colors.text, fontSize: 17, fontWeight: '600' },
  meta: { color: colors.muted, fontSize: 13 },
});
