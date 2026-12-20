import { expect, type Page } from '@playwright/test';

/**
 * Cuentas de `seed_demo` (correo con prefijo demo.). Valeria es tutora aprobada; Laura, aprendiza.
 * Son ficticias y solo existen en la base temporal del E2E.
 */
export const TUTORA = 'demo.vrojas@unal.edu.co';
export const APRENDIZ = 'demo.lbenitez@unal.edu.co';

/**
 * Ingreso sin Google: el formulario de correo de `/ingresar` llama a `POST /api/auth/email/`.
 * Ese endpoint solo existe con ALLOW_EMAIL_LOGIN activo (por defecto, solo con DEBUG). El E2E lo activa
 * en su propio servidor; producción no lo tiene.
 */
export async function ingresarConCorreo(page: Page, correo: string): Promise<void> {
  await page.goto('/ingresar');
  await page.getByLabel('Correo institucional').fill(correo);
  await page.getByRole('button', { name: 'Ingresar con mi correo' }).click();
  await expect(menuPrincipal(page).getByRole('link', { name: /Mis tutorías/ })).toBeVisible();
}

export function menuPrincipal(page: Page) {
  return page.getByRole('navigation', { name: 'Principal' });
}

/** Tarjetas de la cartelera y de las listas: cada una enlaza a su publicación. */
export function tarjetasDePublicacion(page: Page) {
  return page.locator('a[href^="/publicaciones/"]');
}
