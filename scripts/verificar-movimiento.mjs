// Comprueba que las animaciones de entrada se desactivan con prefers-reduced-motion (issue #23).
// Uso: PLAYWRIGHT_CORE=... CHROME_PATH=... node scripts/verificar-movimiento.mjs --base http://localhost:4173
const args = Object.fromEntries(process.argv.slice(2).reduce((acc, cur, i, arr) => {
  if (cur.startsWith('--')) acc.push([cur.slice(2), arr[i + 1]]);
  return acc;
}, []));
const BASE = (args.base || 'http://localhost:4173').replace(/\/$/, '');
const { chromium } = await import(process.env.PLAYWRIGHT_CORE || 'playwright-core');
const browser = await chromium.launch({ executablePath: process.env.CHROME_PATH || undefined, args: ['--no-sandbox'] });
const salida = {};
for (const modo of ['no-preference', 'reduce']) {
  const page = await browser.newPage({ viewport: { width: 390, height: 844 }, reducedMotion: modo });
  await page.goto(`${BASE}/cartelera`, { waitUntil: 'networkidle' });
  salida[modo] = await page.evaluate(() => {
    const li = document.querySelector('.rise');
    const main = document.querySelector('main [class*="_page_"]');
    const cs = li ? getComputedStyle(li) : null;
    return {
      tarjetasConRise: document.querySelectorAll('.rise').length,
      duracionAnimacion: cs ? cs.animationDuration : null,
      nombreAnimacion: cs ? cs.animationName : null,
      paginaConAnimacion: main ? getComputedStyle(main).animationName : null,
    };
  });
  await page.close();
}
await browser.close();
console.log(JSON.stringify(salida, null, 2));
