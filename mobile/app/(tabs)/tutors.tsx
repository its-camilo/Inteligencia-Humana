import { Text, StyleSheet } from 'react-native';
import { listTutors } from '../../src/api/endpoints';
import type { TutorCard } from '../../src/api/types';
import { useLoad } from '../../src/hooks/useLoad';
import { formatRating } from '../../src/lib/format';
import { Card, ListView } from '../../src/ui/components';
import { colors } from '../../src/ui/theme';

export default function TutorsScreen() {
  const { data, error, loading, reload } = useLoad(listTutors);

  return (
    <ListView<TutorCard>
      items={data}
      loading={loading}
      error={error}
      onReload={reload}
      emptyText="No hay tutores disponibles por ahora."
      keyOf={(tutor) => String(tutor.id)}
      renderItem={(tutor) => (
        <Card>
          <Text style={styles.name}>{tutor.fullName}</Text>
          {tutor.program ? <Text style={styles.meta}>{tutor.program}</Text> : null}
          {tutor.tutorProfile?.bio ? (
            <Text style={styles.bio} numberOfLines={3}>
              {tutor.tutorProfile.bio}
            </Text>
          ) : null}
          <Text style={styles.meta}>
            Calificación: {formatRating(tutor.ratingAvg, tutor.ratingCount)} · Tutorías realizadas:{' '}
            {tutor.completedTutorings}
          </Text>
        </Card>
      )}
    />
  );
}

const styles = StyleSheet.create({
  name: { color: colors.text, fontSize: 17, fontWeight: '600' },
  meta: { color: colors.muted, fontSize: 13 },
  bio: { color: colors.text, fontSize: 14 },
});
