import { expect, test } from '@playwright/test';
import { menuPrincipal, tarjetasDePublicacion } from './helpers';

test.describe('Inicio y cartelera', () => {
  test('la portada carga con enlace a la cartelera', async ({ page }) => {
    await page.goto('/');
    await expect(page.getByRole('heading', { level: 1 })).toBeVisible();
    await expect(menuPrincipal(page).getByRole('link', { name: 'Cartelera' })).toBeVisible();
  });

  test('la cartelera carga y la búsqueda filtra por palabra', async ({ page }) => {
    await page.goto('/cartelera');
    await expect(page.getByRole('heading', { level: 1, name: 'Cartelera' })).toBeVisible();

    const tarjetas = tarjetasDePublicacion(page);
    await expect(tarjetas.first()).toBeVisible();
    const total = await tarjetas.count();
    expect(total).toBeGreaterThan(1);

    await page.getByPlaceholder('Buscar por palabra').fill('dibujo');
    await expect(page).toHaveURL(/[?&]q=dibujo/);
    // La búsqueda se aplica con una pausa de 300 ms: se espera a que la lista quede filtrada.
    await expect.poll(() => tarjetas.count()).toBeLessThan(total);
    await expect(tarjetas.first()).toContainText(/dibujo/i);
  });
});

test.describe('Tutores', () => {
  test('la lista de tutores filtra y abre el perfil de una tutora', async ({ page }) => {
    await page.goto('/tutores');
    await expect(page.getByRole('heading', { level: 1, name: 'Tutores' })).toBeVisible();

    await page.getByPlaceholder('Nombre o tema').fill('Valeria');
    const tarjeta = page.getByRole('link', { name: /Valeria Rojas Peña/ });
    await expect(tarjeta).toBeVisible();
    await tarjeta.click();

    await expect(page).toHaveURL(/\/tutores\/\d+$/);
    await expect(page.getByRole('heading', { level: 1, name: 'Valeria Rojas Peña' })).toBeVisible();
    await expect(page.getByRole('heading', { level: 2, name: 'Materias' })).toBeVisible();
  });
});
