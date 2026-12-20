import { expect, test } from '@playwright/test';
import { menuPrincipal, tarjetasDePublicacion } from './helpers';

test.describe('Detalle de publicación y navegación principal', () => {
  test('abrir una publicación muestra su detalle y el menú lleva a cada sección', async ({ page }) => {
    await page.goto('/cartelera');
    const tarjeta = tarjetasDePublicacion(page).first();
    await expect(tarjeta).toBeVisible();
    await tarjeta.click();

    await expect(page).toHaveURL(/\/publicaciones\/\d+$/);
    await expect(page.getByRole('heading', { level: 1 })).toBeVisible();

    await menuPrincipal(page).getByRole('link', { name: 'Tutores' }).click();
    await expect(page).toHaveURL(/\/tutores$/);
    await expect(page.getByRole('heading', { level: 1, name: 'Tutores' })).toBeVisible();

    await menuPrincipal(page).getByRole('link', { name: 'Cartelera' }).click();
    await expect(page).toHaveURL(/\/cartelera$/);
    await expect(page.getByRole('heading', { level: 1, name: 'Cartelera' })).toBeVisible();
  });
});
