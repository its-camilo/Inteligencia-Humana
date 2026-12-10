import { Text, View, StyleSheet } from 'react-native';
import { listPosts } from '../../src/api/endpoints';
import type { PostView } from '../../src/api/types';
import { useLoad } from '../../src/hooks/useLoad';
import { Card, ListView } from '../../src/ui/components';
import { colors, spacing } from '../../src/ui/theme';
import { formatCop, formatDateTime, modalityLabel, postStatusLabel, postTypeLabel } from '../../src/lib/format';

export default function BoardScreen() {
  const { data, error, loading, reload } = useLoad(listPosts);

  return (
    <ListView<PostView>
      items={data}
      loading={loading}
      error={error}
      onReload={reload}
      emptyText="Todavía no hay publicaciones."
      keyOf={(post) => String(post.id)}
      renderItem={(post) => (
        <Card>
          <Text style={styles.type}>
            {postTypeLabel[post.type]} · {post.subject.name}
          </Text>
          <Text style={styles.title}>{post.title}</Text>
          <Text style={styles.meta}>
            {formatDateTime(post.startsAt)} · {modalityLabel[post.modality]} · {postStatusLabel[post.status]}
          </Text>
          <View style={styles.footer}>
            <Text style={styles.price}>{formatCop(post.price)}</Text>
            <Text style={styles.meta}>{post.author.fullName}</Text>
          </View>
        </Card>
      )}
    />
  );
}

const styles = StyleSheet.create({
  type: { color: colors.primary, fontSize: 13, fontWeight: '600' },
  title: { color: colors.text, fontSize: 17, fontWeight: '600' },
  meta: { color: colors.muted, fontSize: 13 },
  footer: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center', marginTop: spacing.xs },
  price: { color: colors.text, fontSize: 15, fontWeight: '700' },
});
