/**
 * Adaptador HTTP de los puertos contra la API de Django (rutas en backend/accounts, catalog y tutoring: urls.py).
 */
import { slotsToPayload } from '@/domain/weekdaySlots';
import type {
  Account, AdminMetrics, AdminReview, AttendanceStanding, PostTimeline, TimelinePostRow, MyReview, NotificationList, TutorReviews, AssistantResult, AuditPage, Category, ChatMessage, CheckoutLink, PostFilters,
  PostResponseView, PostView, SessionPayments, SessionView, Subject, SyntheticDataStatus,
  TutorCard, TutorReview, PublicAccountDetail, WaitlistEntry, AdminPayout, LearnerPayoutView, TutorPayoutView,
  PostPayment, ResponseResult, AdminRefund, Page, AdminAccount, AdminSubject, AdminAttendanceAppeal, AppealStatus,
} from '@/domain/types';
import type { AssistantReply, ConfirmOutcome } from '@/domain/assistant';
import type { DataRepositories, PayoutRequestInput, PostEditChanges, SignInResult } from '@/domain/ports';
import { isUnavailable, toDate, type AccountDetailsDraft, type DirectRequestDraft } from '@/domain/rules';
import { createHttpClient, snake, tokens } from './httpClient';

type SignInResponse =
  | { access: string; refresh: string }
  | { signUpRequired: true; signUpToken: string; fullName: string; institutionalEmail: string };

const schedule = (d: Pick<DirectRequestDraft, 'date' | 'startTime' | 'endTime'>) => ({
  startsAt: toDate(d.date, d.startTime).toISOString(),
  endsAt: toDate(d.date, d.endTime).toISOString(),
});

export function createHttpRepositories(baseUrl: string, options: { emailLogin?: boolean } = {}): DataRepositories {
  const http = createHttpClient(baseUrl);
  const qs = (o: object) => {
    const p = new URLSearchParams();
    Object.entries(o).forEach(([k, v]) => { if (v) p.set(snake(k), String(v)); });
    const s = p.toString();
    return s ? `?${s}` : '';
  };

  /**
   * El catálogo casi no cambia y lo piden varias pantallas. Se pide una vez por sesión de página
   * y todas las llamadas comparten la misma promesa. Si falla, se descarta para reintentar.
   */
  let catalog: Promise<{ categories: Category[]; subjects: Subject[] }> | null = null;
  const catalogOnce = () => {
    if (!catalog) {
      catalog = Promise.all([http.get<Category[]>('/categories/'), http.get<Subject[]>('/subjects/')])
        .then(([categories, subjects]) => ({ categories, subjects }))
        .catch((err: unknown) => { catalog = null; throw err; });
    }
    return catalog;
  };

  /** El backend responde tokens si la cuenta existe, o pide completar el registro. */
  const toSignInResult = async (r: SignInResponse): Promise<SignInResult> => {
    if ('signUpRequired' in r) {
      return { status: 'needs-sign-up', signUpToken: r.signUpToken, fullName: r.fullName, institutionalEmail: r.institutionalEmail };
    }
    tokens.set(r.access, r.refresh);
    return { status: 'signed-in', account: await http.get<Account>('/accounts/me/') };
  };

  /**
   * La cartelera sin filtros es igual para todas las personas, y la piden la portada y la propia
   * cartelera. Se comparte una sola petición durante 30 s (el mismo TTL del caché del servidor).
   * Cualquier cambio de publicaciones desde esta pestaña la descarta. Si falla, no se guarda.
   */
  const BOARD_TTL_MS = 30_000;
  let board: { at: number; load: Promise<PostView[]> } | null = null;
  const dropBoard = () => { board = null; };
  const boardList = (f: PostFilters): Promise<PostView[]> => {
    if (Object.values(f).some(Boolean)) return http.get<PostView[]>(`/posts/${qs(f)}`);
    if (!board || Date.now() - board.at > BOARD_TTL_MS) {
      const load: Promise<PostView[]> = http.get<PostView[]>('/posts/').catch((err: unknown) => {
        if (board?.load === load) board = null;
        throw err;
      });
      board = { at: Date.now(), load };
    }
    return board.load;
  };
  /** Las mutaciones descartan la cartelera compartida al terminar, aunque fallen. */
  const changes = <T,>(p: Promise<T>): Promise<T> => p.finally(dropBoard);

  return {
    auth: {
      currentAccount: async () => {
        if (!tokens.access) return null;
        try {
          return await http.get<Account>('/accounts/me/');
        } catch (e) {
          // Sin red o con el servidor caído la sesión sigue guardada: se avisa y se reintenta, no se trata como visitante.
          if (isUnavailable(e)) throw e;
          return null;
        }
      },
      signInWithGoogle: async (credential) => toSignInResult(await http.post<SignInResponse>('/auth/google/', { credential })),
      ...(options.emailLogin
        ? { emailSignIn: async (email: string) => toSignInResult(await http.post<SignInResponse>('/auth/email/', { email })) }
        : {}),
      /** Administrador local: usuario y contraseña propios, sin Google. */
      adminSignIn: async (username: string, password: string) =>
        toSignInResult(await http.post<SignInResponse>('/auth/admin/', { username, password })),
      completeSignUp: async (input) => {
        const t = await http.post<{ access: string; refresh: string }>('/accounts/register/', input);
        tokens.set(t.access, t.refresh);
        return http.get<Account>('/accounts/me/');
      },
      logout: async () => { tokens.clear(); },
    },
    catalog: {
      categories: () => catalogOnce().then((c) => c.categories),
      subjects: () => catalogOnce().then((c) => c.subjects),
    },
    posts: {
      list: (f = {}) => boardList(f),
      listPage: (f, page, pageSize) => http.get<Page<PostView>>(`/posts/${qs({ ...f, page, pageSize })}`),
      get: (id) => http.get<PostView>(`/posts/${id}/`),
      create: (_authorId, d) => changes(http.post<PostView>('/posts/', {
        type: d.type, subjectId: d.subjectId, title: d.title, description: d.description,
        modality: d.modality, place: d.place, price: d.price, capacity: d.capacity, ...schedule(d),
      })),
      cancel: (_a, id) => changes(http.post(`/posts/${id}/cancel/`)),
      responses: (_a, id) => http.get<PostResponseView[]>(`/posts/${id}/responses/`),
      respond: (_a, id, message) => changes(http.post<ResponseResult>(`/posts/${id}/responses/`, { message })),
      withdraw: (_a, rid) => changes(http.post(`/responses/${rid}/withdraw/`)),
      accept: (_a, rid) => changes(http.post(`/responses/${rid}/accept/`)),
      myResponses: () => http.get<(PostResponseView & { post: PostView })[]>('/responses/mine/'),
      requestTutor: (_a, tutorId, d) => changes(http.post<PostView>(`/tutors/${tutorId}/requests/`, {
        subjectId: d.subjectId, title: d.title, description: d.description,
        modality: d.modality, place: d.place, price: d.price, ...schedule(d),
      })),
      incoming: () => http.get<PostView[]>('/requests/incoming/'),
      update: (_a, id, edit: PostEditChanges) => changes(http.patch<PostView>(`/posts/${id}/`, edit)),
      answer: (_t, postId, accept) => changes(http.post(`/posts/${postId}/answer/`, { accept })),
    },
    sessions: {
      mine: () => http.get<SessionView[]>('/sessions/mine/'),
      cancel: (_a, id) => http.post(`/sessions/${id}/cancel/`),
      reportAttendance: (_a, id, attendeeId, attended) =>
        http.post(`/sessions/${id}/attendance/`, { accountId: attendeeId, attended }),
      attendanceStanding: () => http.get<AttendanceStanding>('/attendance/mine/'),
      appealAbsence: (_a, reportId, text) => http.post(`/attendance/reports/${reportId}/appeal/`, { text: text.trim() }),
    },
    profiles: {
      publicAccount: (id) => http.get<PublicAccountDetail>(`/accounts/${id}/`),
      searchTutors: (f = {}) => http.get<TutorCard[]>(`/tutors/${qs(f)}`),
      searchTutorsPage: (f, page, pageSize) => http.get<Page<TutorCard>>(`/tutors/${qs({ ...f, page, pageSize })}`),
      saveTutorProfile: (_a, profile) => changes(http.put<Account>('/accounts/me/tutor-profile/', {
        ...profile, availability: slotsToPayload(profile.availability),
      })),
      saveAccountDetails: (_a, d: AccountDetailsDraft) => http.patch<Account>('/accounts/me/', {
        program: d.program.trim(), semester: d.semester, phone: d.phone.trim(),
      }),
      setActiveRole: (_a, role) => http.patch<Account>('/accounts/me/', { activeRole: role }),
      exportMyData: (format) => http.blob(`/accounts/me/export/?formato=${format}`),
    },
    admin: {
      syntheticData: () => http.get<SyntheticDataStatus>('/admin/synthetic-data/'),
      setSyntheticDataEnabled: (enabled) => http.patch<SyntheticDataStatus>('/admin/synthetic-data/', { enabled }),
      tutors: (status) => http.get<TutorReview[]>(`/admin/tutors/${qs({ status })}`),
      reviewTutor: (id, d) => changes(http.post<TutorReview>(
        `/admin/tutors/${id}/${d.approve ? 'approve' : 'reject'}/`, { reason: d.reason.trim() })),
      audit: (f = {}) => http.get<AuditPage>(`/admin/audit/${qs(f)}`),
      accounts: (f = {}) => http.get<Page<AdminAccount>>(`/admin/accounts/${qs(f)}`),
      setAccountActive: (id, active, reason) => http.post<AdminAccount>(`/admin/accounts/${id}/active/`, { active, reason: (reason ?? '').trim() }),
      subjects: () => http.get<AdminSubject[]>('/admin/subjects/'),
      createSubject: (d) => changes(http.post<AdminSubject>('/admin/subjects/', { name: d.name.trim(), categoryId: d.categoryId })),
      updateSubject: (id, d) => changes(http.put<AdminSubject>(`/admin/subjects/${id}/`, { name: d.name.trim(), categoryId: d.categoryId })),
      deleteSubject: (id) => changes(http.delete<void>(`/admin/subjects/${id}/`)),
      metrics: (f = {}) => http.get<AdminMetrics>(`/admin/metrics/${qs(f)}`),
      timelinePosts: (text) => http.get<TimelinePostRow[]>(`/admin/timeline/posts/${qs({ text })}`),
      timeline: (postId) => http.get<PostTimeline>(`/admin/timeline/${qs({ postId })}`),
      reviews: (status) => http.get<AdminReview[]>(`/admin/reviews/${qs({ status })}`),
      moderateReview: (id, d) => http.post<AdminReview>(`/admin/reviews/${id}/${d.hide ? 'hide' : 'restore'}/`, { reason: (d.reason ?? '').trim() }),
      attendanceAppeals: (status?: AppealStatus) => http.get<AdminAttendanceAppeal[]>(`/admin/attendance-appeals/${qs({ status })}`),
      resolveAttendanceAppeal: (id, d) => http.post<AdminAttendanceAppeal>(`/admin/attendance-appeals/${id}/resolve/`, {
        decision: d.uphold ? 'UPHOLD' : 'REVOKE', note: d.note.trim(),
      }),
      payouts: (status) => http.get<AdminPayout[]>(`/admin/payments/payouts/${qs({ status })}`),
      approvePayout: (id) => http.post<AdminPayout>(`/admin/payments/payouts/${id}/approve/`),
      rejectPayout: (id, reason) => http.post<AdminPayout>(`/admin/payments/payouts/${id}/reject/`, { reason: reason.trim() }),
      markPayoutSent: (id, sentOn, reference) => http.post<AdminPayout>(
        `/admin/payments/payouts/${id}/mark-sent/`, { sentOn, reference: reference.trim() }),
      payoutEvidence: (payoutId, evidenceId) => http.blob(`/admin/payments/payouts/${payoutId}/evidence/${evidenceId}/`),
      refunds: () => http.get<AdminRefund[]>('/admin/payments/refunds/'),
      markRefunded: (id) => http.post<AdminRefund>(`/admin/payments/${id}/mark-refunded/`),
    },
    payouts: {
      tutorView: (sessionId) => http.get<TutorPayoutView>(`/payments/payouts/sessions/${sessionId}/`),
      request: (sessionId, input: PayoutRequestInput) => {
        const form = new FormData();
        form.set('summary', input.summary.trim());
        input.files.forEach((file) => form.append('files', file));
        return http.upload<TutorPayoutView>(`/payments/payouts/sessions/${sessionId}/request/`, form);
      },
      learnerView: (sessionId) => http.get<LearnerPayoutView>(`/payments/payouts/sessions/${sessionId}/`),
    },
    chat: {
      list: (sessionId, afterId) => http.get<ChatMessage[]>(`/sessions/${sessionId}/messages/${qs({ after: afterId })}`),
      send: (sessionId, body) => http.post<ChatMessage>(`/sessions/${sessionId}/messages/`, { body }),
    },
    favorites: {
      list: () => http.get<TutorCard[]>('/favorites/'),
      offers: () => http.get<PostView[]>('/favorites/offers/'),
      follow: (id) => http.put<void>(`/tutors/${id}/favorite/`),
      unfollow: (id) => http.delete<void>(`/tutors/${id}/favorite/`),
    },
    waitlist: {
      mine: () => http.get<WaitlistEntry[]>('/waitlist/mine/'),
      join: (postId) => changes(http.post<void>(`/posts/${postId}/waitlist/`)),
      leave: (postId) => changes(http.delete<void>(`/posts/${postId}/waitlist/`)),
      giveUpSeat: (postId) => changes(http.post<void>(`/posts/${postId}/leave/`)),
    },
    payments: {
      checkout: (sessionId) => http.post<CheckoutLink>('/payments/checkout/', { sessionId }),
      forSession: (sessionId) => http.get<SessionPayments>(`/payments/sessions/${sessionId}/`),
      confirm: (sessionId, transactionId) => http.post<SessionPayments>('/payments/confirm/', { sessionId, transactionId }),
      checkoutOffer: (postId) => http.post<CheckoutLink>('/payments/checkout/', { postId }),
      checkoutRequest: (responseId) => http.post<CheckoutLink>('/payments/checkout/', { responseId }),
      postStatus: (postId) => http.get<PostPayment>(`/payments/posts/${postId}/`),
      confirmPost: (postId, transactionId) => http.post<PostPayment>('/payments/confirm/', { postId, transactionId }),
    },
    assistant: {
      search: (query) => http.post<AssistantResult>('/ai/search/', { query }),
      message: (input) => http.post<AssistantReply>('/assistant/message/', {
        text: input.text,
        draftToken: input.draftToken ?? null,
        pick: input.pick ?? null,
      }),
      confirm: (proposalId) => http.post<ConfirmOutcome>(`/assistant/proposals/${proposalId}/confirm/`),
      cancel: async (proposalId) => { await http.post(`/assistant/proposals/${proposalId}/cancel/`); },
      clearHistory: async () => { await http.delete<void>('/assistant/history/'); },
    },
    reviews: {
      forTutor: (tutorId) => http.get<TutorReviews>(`/tutors/${tutorId}/reviews/`),
      create: (sessionId, rating, comment) => http.post<MyReview>(`/sessions/${sessionId}/review/`, { rating, comment }),
    },
    notifications: {
      list: () => http.get<NotificationList>('/notifications/'),
      unreadCount: async () => (await http.get<{ count: number }>('/notifications/unread-count/')).count,
      markRead: async (id) => { await http.post(`/notifications/${id}/read/`); },
      markAllRead: () => http.post<void>('/notifications/read-all/'),
    },
  };
}
