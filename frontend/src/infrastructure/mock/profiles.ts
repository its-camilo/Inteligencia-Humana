/** Perfiles públicos, tutores y datos de cuenta en el adaptador en memoria. */
import type { ProfileRepository } from '../../domain/ports.ts';
import type { TutorCard } from '../../domain/types.ts';
import { pageOf } from '../../domain/pagination.ts';
import {
  DomainError, validateAccountDetails, type AccountDetailsDraft,
} from '../../domain/rules.ts';
import { matchesSearch } from '../../domain/search.ts';
import type { StoredAccount } from './seed.ts';
import type { MockContext } from './mockContext';

export function createProfilesMock(ctx: MockContext): ProfileRepository {
  const { db, save, delay, nextId, stored, withReputation, toReputed } = ctx;

  const toTutorCard = (a: StoredAccount): TutorCard => ({
    ...toReputed(a), program: a.program, semester: a.semester ?? null, tutorProfile: a.tutorProfile!,
  });

  const repo: ProfileRepository = {
    async publicAccount(id) {
      const a = stored(id);
      // Igual que GET /accounts/<id>/: la cuenta de administración no es un perfil de la comunidad.
      if (a.isAdmin) throw new DomainError('NOT_FOUND', 'No encontramos esa cuenta.');
      return delay({
        ...toReputed(a), program: a.program, semester: a.semester ?? null, tutorProfile: a.tutorProfile,
      });
    },
    async searchTutors(filters = {}) {
      const day = filters.weekday;
      const tutors = db.accounts
        .filter((a) => a.tutorProfile?.active)
        .filter((a) => !filters.subjectId || a.tutorProfile!.subjectIds.includes(filters.subjectId))
        .filter((a) => !day || a.tutorProfile!.availability.some((s) => s.weekday === null || String(s.weekday) === day))
        .filter((a) => matchesSearch(filters.text, a.fullName, a.tutorProfile!.bio,
          ...a.tutorProfile!.subjectIds.map((id) => db.subjects.find((x) => x.id === id)?.name)))
        .sort((a, b) => a.fullName.localeCompare(b.fullName))
        .map(toTutorCard);
      return delay(tutors);
    },
    async searchTutorsPage(filters, page, pageSize) {
      return pageOf(await repo.searchTutors(filters), page, pageSize);
    },
    async saveTutorProfile(accountId, profile) {
      const a = stored(accountId);
      if (profile.active && profile.subjectIds.length === 0) {
        throw new DomainError('INVALID', 'Elige al menos una materia que puedas enseñar.');
      }
      a.tutorProfile = { id: a.tutorProfile?.id ?? nextId('tp'), accountId, ...profile };
      save();
      return delay(withReputation(a));
    },
    async saveAccountDetails(accountId, details: AccountDetailsDraft) {
      const a = stored(accountId);
      const problem = Object.values(validateAccountDetails(details))[0];
      if (problem) throw new DomainError('INVALID', problem);
      a.program = details.program.trim();
      a.semester = details.semester;
      a.phone = details.phone.trim();
      save();
      return delay(withReputation(a));
    },
    /** Issue #93, punto 5: la misma forma de datos que el servidor (accounts/export.py), en la demo. */
    async exportMyData(format) {
      const meId = db.currentAccountId;
      if (!meId) throw new DomainError('FORBIDDEN', 'Ingresa para descargar tus datos.');
      const me = stored(meId);
      const sessions = db.sessions.filter((x) => x.participants.some((p) => p.accountId === meId));
      const data = {
        exportado_el: new Date().toISOString(),
        cuenta: { id: me.id, correo_institucional: me.institutionalEmail, nombre_completo: me.fullName, facultad: me.faculty,
          programa: me.program, semestre: me.semester ?? null, telefono: me.phone ?? '', rol_activo: me.activeRole },
        perfil_tutor: me.tutorProfile ? { estado_de_revision: me.tutorProfile.approvalStatus, biografia: me.tutorProfile.bio,
          activo: me.tutorProfile.active } : null,
        tutorias: sessions.map((x) => {
          const post = db.posts.find((p) => p.id === x.postId)!;
          const mine = x.participants.find((p) => p.accountId === meId)!;
          const others = x.participants.filter((p) => p.accountId !== meId).map((p) => stored(p.accountId).fullName);
          return { tutoria_id: x.id, titulo: post.title, precio_cop: post.price, comienza: post.startsAt,
            termina: post.endsAt, estado: x.status, mi_rol: mine.role, contraparte: others.join(', ') };
        }),
        resenas_escritas: (ctx.reviews()).filter((r) => r.reviewerId === meId).map((r) => ({
          tutoria_id: r.sessionId, calificacion: r.rating, comentario: r.comment, estado: r.status })),
        resenas_recibidas: (ctx.reviews()).filter((r) => r.tutorId === meId).map((r) => ({
          tutoria_id: r.sessionId, calificacion: r.rating, comentario: r.comment, estado: r.status })),
      };
      if (format === 'json') {
        return Promise.resolve(new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' }));
      }
      const rows = [`[Cuenta]`, ...Object.entries(data.cuenta).map(([k, v]) => `${k},${String(v ?? '')}`)];
      rows.push('', '[Tutorías]', ...data.tutorias.map((t) => `${t.tutoria_id},${t.titulo},${t.estado},${t.contraparte}`));
      rows.push('', '[Reseñas escritas]', ...data.resenas_escritas.map((r) => `${r.tutoria_id},${r.calificacion},${r.estado}`));
      return Promise.resolve(new Blob(['\ufeff' + rows.join('\r\n')], { type: 'text/csv' }));
    },
    async setActiveRole(accountId, role) {
      const a = stored(accountId);
      if (role === 'TUTOR' && !a.tutorProfile?.active) {
        throw new DomainError('NOT_TUTOR', 'Primero activa tu perfil de tutor.');
      }
      a.activeRole = role; save();
      return delay(withReputation(a));
    },
  };
  return repo;
}
