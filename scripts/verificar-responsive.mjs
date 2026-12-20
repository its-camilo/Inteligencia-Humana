// Verificación responsive headless (issue #26): desborde horizontal, tamaño de campos,
// objetivos táctiles y capturas. Uso:
//
//   npx vite preview --port 4173 &            (desde frontend/, tras npm run build)
//   PLAYWRIGHT_CORE=/ruta/a/playwright-core/index.mjs node ../scripts/verificar-responsive.mjs \
//     --base http://localhost:4173 --out /tmp/responsive
//
// PLAYWRIGHT_CORE apunta a la librería playwright-core y a un Chromium instalado (no se
// descarga nada del repo). Si no se define, se intenta importar 'playwright-core' desde el
// directorio actual. Por cada ruta y ancho imprime un objeto JSON con:
//   - hOverflow: px de desborde horizontal (debe ser 0 en móvil).
//   - elementosFueraDePantalla: elementos cuyo borde derecho supera el ancho de la ventana.
//   - camposMenores16px: campos de texto con font-size computado < 16 px (zoom automático en iOS).
//   - objetivosMenores44px: controles de bloque (botones, enlaces de bloque, selects) con alto o
//     ancho < 44 px. Los enlaces en línea dentro de un párrafo se excluyen.
//   - capturas: PNG a 390 px en --out.

const args = Object.fromEntries(process.argv.slice(2).reduce((acc, cur, i, arr) => {
  if (cur.startsWith('--')) acc.push([cur.slice(2), arr[i + 1]]);
  return acc;
}, []));

const BASE = args.base || 'http://localhost:4173';
const OUT = args.out || '/tmp/responsive';
const ANCHOS = (args.widths || '320,390,768,1440').split(',').map(Number);
const RUTAS = (args.routes || '/,/cartelera,/tutores,/ingresar,/registro,/ayuda,/privacidad,/terminos,/asistente,/mis-tutorias,/perfil,/publicar,/admin')
  .split(',');

const modulo = await import(process.env.PLAYWRIGHT_CORE || 'playwright-core');
const { chromium } = modulo;
const { mkdirSync } = await import('node:fs');
mkdirSync(OUT, { recursive: true });

const browser = await chromium.launch({
  executablePath: process.env.CHROME_PATH || undefined,
  args: ['--no-sandbox'],
});

const resultados = [];
for (const ruta of RUTAS) {
  for (const ancho of ANCHOS) {
    const page = await browser.newPage({ viewport: { width: ancho, height: 844 }, deviceScaleFactor: 1 });
    const url = BASE.replace(/\/$/, '') + ruta;
    await page.goto(url, { waitUntil: 'networkidle' });
    await page.waitForTimeout(900); // deja terminar las entradas (animaciones) antes de medir

    const medida = await page.evaluate((anchoVentana) => {
      const visible = (el) => {
        const r = el.getBoundingClientRect();
        const cs = getComputedStyle(el);
        return r.width > 0 && r.height > 0 && cs.visibility !== 'hidden' && cs.display !== 'none';
      };
      const etiqueta = (el) => {
        const txt = (el.innerText || el.getAttribute('aria-label') || el.value || '').trim().slice(0, 40);
        const cls = typeof el.className === 'string' ? el.className.split(' ')[0] : '';
        return `${el.tagName.toLowerCase()}${cls ? '.' + cls : ''}${txt ? ' "' + txt + '"' : ''}`;
      };
      const hOverflow = Math.max(0, document.documentElement.scrollWidth - document.documentElement.clientWidth);

      const fueraDePantalla = [];
      const recortados = [];
      for (const el of document.querySelectorAll('body *')) {
        if (!visible(el)) continue;
        const r = el.getBoundingClientRect();
        if (r.right > anchoVentana + 1 && r.width > 0) {
          // Un contenedor con overflow oculto corta el elemento sin que la página tenga scroll.
          // Se reporta aparte: el usuario no ve esa parte (p. ej., el botón «Buscar» del hero).
          let p = el.parentElement, recorte = false;
          while (p && p !== document.body) {
            const ov = getComputedStyle(p).overflowX;
            if (ov === 'hidden' || ov === 'clip') { recorte = true; break; }
            p = p.parentElement;
          }
          (recorte ? recortados : fueraDePantalla).push(etiqueta(el));
        }
      }

      const camposMenores16px = [];
      for (const el of document.querySelectorAll('input, select, textarea')) {
        const tipo = (el.getAttribute('type') || 'text').toLowerCase();
        if (['hidden', 'checkbox', 'radio', 'submit', 'button', 'file', 'range', 'color'].includes(tipo)) continue;
        const fs = parseFloat(getComputedStyle(el).fontSize);
        if (fs < 16) camposMenores16px.push(`${etiqueta(el)} ${fs}px`);
      }

      const objetivosMenores44px = [];
      const candidatos = document.querySelectorAll('a, button, select, [role="button"], input[type="submit"], input[type="button"]');
      for (const el of candidatos) {
        if (!visible(el)) continue;
        const cs = getComputedStyle(el);
        if (cs.display === 'inline') continue; // enlace en línea dentro de un texto
        const r = el.getBoundingClientRect();
        if (r.bottom < 0) continue; // enlace de salto: queda fuera de pantalla hasta recibir foco
        if (r.width < 44 || r.height < 44) {
          objetivosMenores44px.push(`${etiqueta(el)} ${Math.round(r.width)}x${Math.round(r.height)}`);
        }
      }
      return { hOverflow, fueraDePantalla, recortados, camposMenores16px, objetivosMenores44px };
    }, ancho);

    const finalUrl = new URL(page.url()).pathname;
    if (ancho === 390) {
      await page.screenshot({ path: `${OUT}/${(ruta.replace(/\//g, '_') || 'inicio')}.png`, fullPage: true });
    }
    resultados.push({
      ruta,
      rutaFinal: finalUrl,
      ancho,
      hOverflow: medida.hOverflow,
      elementosFueraDePantalla: medida.fueraDePantalla.length,
      muestraFuera: medida.fueraDePantalla.slice(0, 3),
      recortadosPorContenedor: medida.recortados.length,
      muestraRecortados: medida.recortados.slice(0, 3),
      camposMenores16px: medida.camposMenores16px.length,
      muestraCampos: medida.camposMenores16px.slice(0, 3),
      objetivosMenores44px: medida.objetivosMenores44px.length,
      muestraObjetivos: medida.objetivosMenores44px.slice(0, 6),
    });
    await page.close();
  }
}

await browser.close();
console.log(JSON.stringify(resultados, null, 2));
