/**
 * Pruebas E2E de los flujos críticos (issue #22). Corren contra un front de desarrollo y la API Django
 * local, con datos de `seed_demo` en una base SQLite temporal. Nunca apuntan a producción.
 *
 * Puertos propios (8010 y 4173) para no reutilizar un servidor de desarrollo ya abierto: si uno está
 * ocupado, la suite falla en vez de correr contra la base equivocada.
 *
 * Guía: frontend/e2e/README.md
 */
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { defineConfig, devices } from '@playwright/test';

const here = path.dirname(fileURLToPath(import.meta.url)); // frontend/
const backendDir = path.resolve(here, '../backend');
const venvPython = path.join(backendDir, '.venv', 'bin', 'python');
// E2E_PYTHON permite usar otro intérprete (en CI, `python`; en Windows, la ruta de su .venv).
const python = process.env.E2E_PYTHON ?? (fs.existsSync(venvPython) ? venvPython : 'python3');

const API_PORT = 8010;
const WEB_PORT = 4173;
const apiUrl = `http://localhost:${API_PORT}`;
const webUrl = `http://localhost:${WEB_PORT}`;
const sqlitePath = path.join(os.tmpdir(), 'inteligencia-humana-e2e.sqlite3');

// Entorno del backend: se parte de un entorno sin DATABASE_URL (si estuviera, Django usaría esa base,
// por ejemplo la de producción) ni llaves de pagos ni de Google.
const inherited = Object.fromEntries(
  Object.entries(process.env).filter(([key]) =>
    !['DATABASE_URL', 'DJANGO_SETTINGS_MODULE', 'REDIS_URL', 'GOOGLE_CLIENT_ID'].includes(key)
    && !key.startsWith('WOMPI_')),
);

export default defineConfig({
  testDir: './e2e',
  testMatch: '**/*.spec.ts',
  fullyParallel: false,
  workers: 1, // Los flujos comparten la base de datos: una sola cadena evita que se pisen.
  retries: 0,
  forbidOnly: !!process.env.CI,
  timeout: 60_000,
  expect: { timeout: 10_000 },
  reporter: process.env.CI ? [['list'], ['html', { open: 'never' }]] : [['list']],
  outputDir: 'test-results',
  use: {
    baseURL: webUrl,
    trace: 'retain-on-failure',
    screenshot: 'only-on-failure',
    locale: 'es-CO',
    timezoneId: 'America/Bogota',
  },
  projects: [{ name: 'chromium', use: { ...devices['Desktop Chrome'] } }],
  webServer: [
    {
      // Base temporal, migrada y sembrada desde cero en cada corrida.
      command: `"${python}" manage.py migrate --noinput && "${python}" manage.py flush --noinput && `
        + `"${python}" manage.py seed_demo && "${python}" manage.py runserver 127.0.0.1:${API_PORT} --noreload`,
      cwd: backendDir,
      url: `${apiUrl}/api/tutors/`,
      reuseExistingServer: false,
      timeout: 240_000,
      stdout: 'pipe',
      env: {
        ...inherited,
        DB_ENGINE: 'sqlite',
        SQLITE_PATH: sqlitePath,
        DEBUG: 'True',
        ALLOW_EMAIL_LOGIN: 'True',
        SECRET_KEY: 'solo-para-e2e-local',
        ALLOWED_HOSTS: 'localhost,127.0.0.1',
        CORS_ALLOWED_ORIGINS: webUrl,
      },
    },
    {
      command: `npx vite --host localhost --port ${WEB_PORT} --strictPort`,
      cwd: here,
      url: webUrl,
      reuseExistingServer: false,
      timeout: 120_000,
      stdout: 'pipe',
      env: {
        ...inherited,
        // Con API: ingreso por correo (sin Google), igual que el README de desarrollo.
        VITE_API_URL: `${apiUrl}/api`,
        VITE_EMAIL_LOGIN: 'true',
        VITE_GOOGLE_CLIENT_ID: '',
      },
    },
  ],
});
