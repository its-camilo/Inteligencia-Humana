import { ActivityIndicator, FlatList, Pressable, RefreshControl, StyleSheet, Text, View, type ListRenderItem } from 'react-native';
import { useState } from 'react';
import { colors, spacing } from './theme';

export function Centered({ children }: { children: React.ReactNode }) {
  return <View style={styles.centered}>{children}</View>;
}

export function Loading() {
  return (
    <Centered>
      <ActivityIndicator size="large" color={colors.primary} />
    </Centered>
  );
}

export function PrimaryButton({ label, onPress, disabled }: { label: string; onPress: () => void; disabled?: boolean }) {
  return (
    <Pressable
      accessibilityRole="button"
      disabled={disabled}
      onPress={onPress}
      style={({ pressed }) => [styles.button, disabled && styles.buttonDisabled, pressed && styles.buttonPressed]}
    >
      <Text style={styles.buttonText}>{label}</Text>
    </Pressable>
  );
}

export function ErrorText({ children }: { children: string }) {
  return <Text style={styles.error}>{children}</Text>;
}

interface ListViewProps<T> {
  items: T[] | null;
  loading: boolean;
  error: string | null;
  onReload: () => Promise<void>;
  emptyText: string;
  keyOf: (item: T) => string;
  renderItem: (item: T) => React.ReactElement;
}

/** Lista con estados de carga, error, vacío y "deslizar para actualizar". */
export function ListView<T>({ items, loading, error, onReload, emptyText, keyOf, renderItem }: ListViewProps<T>) {
  const [refreshing, setRefreshing] = useState(false);

  if (loading && items === null) return <Loading />;
  if (error && items === null) {
    return (
      <Centered>
        <ErrorText>{error}</ErrorText>
        <PrimaryButton label="Reintentar" onPress={() => void onReload()} />
      </Centered>
    );
  }

  const renderRow: ListRenderItem<T> = ({ item }) => renderItem(item);
  const refresh = async () => {
    setRefreshing(true);
    await onReload();
    setRefreshing(false);
  };

  return (
    <FlatList
      data={items ?? []}
      keyExtractor={keyOf}
      renderItem={renderRow}
      contentContainerStyle={styles.list}
      ListEmptyComponent={<Text style={styles.empty}>{emptyText}</Text>}
      refreshControl={<RefreshControl refreshing={refreshing} onRefresh={refresh} tintColor={colors.primary} />}
    />
  );
}

export function Card({ children }: { children: React.ReactNode }) {
  return <View style={styles.card}>{children}</View>;
}

export function Row({ label, value }: { label: string; value: string }) {
  return (
    <View style={styles.row}>
      <Text style={styles.rowLabel}>{label}</Text>
      <Text style={styles.rowValue}>{value}</Text>
    </View>
  );
}

const styles = StyleSheet.create({
  centered: { flex: 1, alignItems: 'center', justifyContent: 'center', padding: spacing.xl, gap: spacing.md, backgroundColor: colors.background },
  list: { padding: spacing.lg, gap: spacing.md, backgroundColor: colors.background, flexGrow: 1 },
  card: { backgroundColor: colors.card, borderRadius: 12, padding: spacing.lg, gap: spacing.sm, borderWidth: StyleSheet.hairlineWidth, borderColor: colors.border },
  button: { backgroundColor: colors.primary, borderRadius: 10, paddingVertical: spacing.md, paddingHorizontal: spacing.xl, alignItems: 'center' },
  buttonDisabled: { opacity: 0.5 },
  buttonPressed: { opacity: 0.85 },
  buttonText: { color: colors.onPrimary, fontSize: 16, fontWeight: '600' },
  error: { color: colors.danger, textAlign: 'center', fontSize: 15 },
  empty: { color: colors.muted, textAlign: 'center', marginTop: spacing.xl, fontSize: 15 },
  row: { flexDirection: 'row', justifyContent: 'space-between', gap: spacing.md },
  rowLabel: { color: colors.muted, fontSize: 14 },
  rowValue: { color: colors.text, fontSize: 14, fontWeight: '500', flexShrink: 1, textAlign: 'right' },
});
