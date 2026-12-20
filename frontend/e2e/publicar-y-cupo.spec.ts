import { expect, test } from '@playwright/test';
import { APRENDIZ, ingresarConCorreo, menuPrincipal, TUTORA } from './helpers';

const TITULO_OFERTA = 'Oferta de prueba E2E: funciones en Python';

test.describe('Publicar una oferta', () => {
  test('una tutora publica una oferta gratuita y la ve en su detalle', async ({ page }) => {
    await ingresarConCorreo(page, TUTORA);
    await page.goto('/publicar?tipo=oferta');
    await expect(page.getByRole('heading', { level: 1, name: 'Ofrecer una clase' })).toBeVisible();

    await page.getByLabel('Materia', { exact: true }).selectOption({ label: 'Programación' });
    await page.getByLabel('Qué vas a enseñar').fill(TITULO_OFERTA);
    await page.getByLabel('Detalles').fill('Publicación creada por la prueba E2E.');
    await page.getByRole('group', { name: 'Modalidad' }).getByRole('button', { name: 'Virtual' }).click();
    await page.getByLabel('Tutoría gratuita (sin pago en Wompi)').check();

    await page.getByRole('button', { name: 'Publicar en la cartelera' }).click();

    await expect(page).toHaveURL(/\/publicaciones\/\d+$/);
    await expect(page.getByRole('heading', { level: 1 })).toContainText(TITULO_OFERTA);
  });
});

test.describe('Tomar cupo en una tutoría gratuita', () => {
  test('una aprendiza toma un cupo y la tutoría aparece en Mis tutorías', async ({ page }) => {
    await ingresarConCorreo(page, APRENDIZ);

    // Oferta gratuita con cupos libres, sembrada por seed_demo.
    await page.goto('/cartelera?ver=ofertas&q=gratuita');
    const oferta = page.getByRole('link', { name: /Tutoría gratuita de prueba \(demo\)/ });
    await expect(oferta).toBeVisible();
    await oferta.click();

    await expect(page.getByRole('heading', { level: 2, name: 'Tomar un cupo' })).toBeVisible();
    await page.getByLabel(/Acepto la fecha, el lugar y el valor/).check();
    await page.getByRole('button', { name: 'Tomar el cupo', exact: true }).click();
    await expect(page.getByRole('heading', { level: 2, name: 'Tienes un cupo' })).toBeVisible();

    await menuPrincipal(page).getByRole('link', { name: /Mis tutorías/ }).click();
    await expect(page).toHaveURL(/\/mis-tutorias$/);
    await expect(page.getByRole('heading', { level: 1, name: 'Mis tutorías' })).toBeVisible();
    await expect(page.getByRole('heading', { level: 2, name: 'Agenda' })).toBeVisible();
    await expect(page.locator('main').getByText('Tutoría gratuita de prueba (demo)').first()).toBeVisible();
  });
});
