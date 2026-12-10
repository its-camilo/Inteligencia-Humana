import type { WaitlistEntry } from '@/domain/types';

const KEY = 'ih-cupos-vistos';

const seen = (): string[] => {
  try { return JSON.parse(localStorage.getItem(KEY) ?? '[]') as string[]; } catch { return []; }
};

/** Cupos que me dieron en una lista de espera y que aún no vi, de clases que no han empezado. */
export const unseenPromotions = (entries: WaitlistEntry[]): WaitlistEntry[] => {
  const done = new Set(seen());
  return entries.filter((e) => e.status === 'PROMOTED' && !done.has(e.id) && new Date(e.post.startsAt) > new Date());
};

export const markPromotionSeen = (id: string) => {
  try { localStorage.setItem(KEY, JSON.stringify([...new Set([...seen(), id])].slice(-200))); } catch { /* noop */ }
};
