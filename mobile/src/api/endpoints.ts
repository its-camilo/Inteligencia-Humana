import { api } from './client';
import { tokenStore } from './tokenStore';
import type { Account, PostView, SessionView, TutorCard } from './types';

type SignInResponse =
  | { access: string; refresh: string }
  | { signUpRequired: true; signUpToken: string; fullName: string; institutionalEmail: string };

export type SignInOutcome = 'signed-in' | 'sign-up-required';

/**
 * Envía el ID token de Google al backend (POST /auth/google/). El backend verifica la firma,
 * que el correo sea @unal.edu.co y que el correo esté verificado.
 */
export async function signInWithGoogle(credential: string): Promise<SignInOutcome> {
  const res = await api.post<SignInResponse>('/auth/google/', { credential });
  if ('signUpRequired' in res) return 'sign-up-required';
  await tokenStore.save(res.access, res.refresh);
  return 'signed-in';
}

export const getMe = () => api.get<Account>('/accounts/me/');
export const listPosts = () => api.get<PostView[]>('/posts/');
export const listTutors = () => api.get<TutorCard[]>('/tutors/');
export const listMySessions = () => api.get<SessionView[]>('/sessions/mine/');
