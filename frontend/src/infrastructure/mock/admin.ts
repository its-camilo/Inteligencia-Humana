/** Interruptor de datos de ejemplo (solo administradores) en el adaptador en memoria. */
import type { AdminRepository } from '@/domain/ports';
import type { SyntheticDataStatus } from '@/domain/types';
import { DomainError } from '@/domain/rules';
import type { MockContext } from './mockContext';

export function createAdminMock(ctx: MockContext): AdminRepository {
  const { db, delay, seedAccountIds } = ctx;
  /** Solo en memoria: el interruptor no sobrevive a recargar la página, y los datos de ejemplo siguen visibles. */
  let syntheticEnabled = true;

  const syntheticStatus = (): SyntheticDataStatus => ({
    enabled: syntheticEnabled,
    demoAccounts: syntheticEnabled ? seedAccountIds.size : 0,
    demoPosts: syntheticEnabled ? db.posts.filter((p) => seedAccountIds.has(p.authorId)).length : 0,
  });

  const assertAdmin = () => {
    const me = db.currentAccountId ? db.accounts.find((a) => a.id === db.currentAccountId) : undefined;
    if (!me?.isAdmin) throw new DomainError('FORBIDDEN', 'Solo administradores pueden cambiar los datos de prueba.');
  };

  return {
    async syntheticData() {
      assertAdmin();
      return delay(syntheticStatus());
    },
    async setSyntheticDataEnabled(enabled) {
      assertAdmin();
      syntheticEnabled = enabled;
      return delay(syntheticStatus());
    },
  };
}
