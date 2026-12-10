/** Ingreso y registro en el adaptador en memoria. */
import type { AuthRepository, SignInResult, SignUpInput } from '@/domain/ports';
import { DomainError, isInstitutionalEmail } from '@/domain/rules';
import { decodeJwtPayload, type GoogleIdClaims } from '@/infrastructure/google/gis';
import { DEMO_EMAIL, type StoredAccount } from './seed';
import type { MockContext } from './mockContext';

export function createAuthMock(ctx: MockContext): AuthRepository {
  const { db, save, delay, nextId, now, withReputation, account } = ctx;
  /** Primeros ingresos pendientes de consentimiento (solo en memoria). */
  const pendingSignUps = new Map<string, { fullName: string; email: string }>();

  const startSignIn = (rawEmail: string, fullName: string): Promise<SignInResult> => {
    const email = rawEmail.trim().toLowerCase();
    if (!isInstitutionalEmail(email)) {
      throw new DomainError('EMAIL_DOMAIN', `${email} no es una cuenta de la Nacional. Usa tu correo @unal.edu.co.`);
    }
    const found = db.accounts.find((x) => x.institutionalEmail === email);
    if (found) {
      db.currentAccountId = found.id; save();
      return delay({ status: 'signed-in', account: withReputation(found) });
    }
    const signUpToken = nextId('signup');
    pendingSignUps.set(signUpToken, { fullName, email });
    return delay({ status: 'needs-sign-up', signUpToken, fullName, institutionalEmail: email });
  };

  return {
    currentAccount: async () => delay(db.currentAccountId ? account(db.currentAccountId) : null),
    /** El mock lee el ID token sin verificar la firma; el backend sí la verifica con google-auth. */
    async signInWithGoogle(credential): Promise<SignInResult> {
      let claims: GoogleIdClaims;
      try { claims = decodeJwtPayload<GoogleIdClaims>(credential); } catch {
        throw new DomainError('BAD_TOKEN', 'Google no devolvió una sesión válida. Intenta de nuevo.');
      }
      if (claims.hd !== 'unal.edu.co') {
        throw new DomainError('EMAIL_DOMAIN', `${claims.email} no es una cuenta de la Nacional. Ingresa con tu correo @unal.edu.co.`);
      }
      const fullName = claims.name ?? [claims.given_name, claims.family_name].filter(Boolean).join(' ');
      return startSignIn(claims.email, fullName);
    },
    async emailSignIn(email) {
      return startSignIn(email, '');
    },
    async completeSignUp(input: SignUpInput) {
      const pending = pendingSignUps.get(input.signUpToken);
      if (!pending) throw new DomainError('SIGN_UP_EXPIRED', 'Vuelve a ingresar con Google para crear tu cuenta.');
      if (!input.consent) {
        throw new DomainError('CONSENT', 'Necesitamos tu autorización de tratamiento de datos para crear la cuenta.');
      }
      if (db.accounts.some((a) => a.institutionalEmail === pending.email)) {
        throw new DomainError('EMAIL_TAKEN', 'Ya existe una cuenta con ese correo. Ingresa con Google.');
      }
      const a: StoredAccount = {
        id: nextId('a'), fullName: input.fullName.trim() || pending.fullName, institutionalEmail: pending.email,
        faculty: input.faculty, activeRole: 'LEARNER', interestCategoryIds: input.interestCategoryIds,
        createdAt: now(), isAdmin: false,
      };
      db.accounts.push(a);
      pendingSignUps.delete(input.signUpToken);
      db.currentAccountId = a.id; save();
      return delay(withReputation(a));
    },
    async demoSignIn() {
      const a = db.accounts.find((x) => x.institutionalEmail === DEMO_EMAIL)!;
      db.currentAccountId = a.id; save();
      return delay(withReputation(a));
    },
    async logout() {
      db.currentAccountId = null; save();
      return delay(undefined);
    },
  };
}
