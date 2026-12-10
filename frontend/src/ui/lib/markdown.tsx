/**
 * Convierte el Markdown sencillo de docs/ (títulos, párrafos, listas, tablas, citas, negrita,
 * enlaces y código) en elementos de React. No usa HTML crudo: no hay forma de inyectar etiquetas.
 */
import { Fragment, type ReactNode } from 'react';
import { Link } from 'react-router-dom';

/** Enlaces entre documentos del repositorio → rutas de la app. */
const INTERNAL: Record<string, string> = {
  'legal/politica-de-privacidad.md': '/privacidad',
  'legal/terminos-y-condiciones.md': '/terminos',
  'AYUDA.md': '/ayuda',
};

function inline(text: string, keyBase: string): ReactNode[] {
  const out: ReactNode[] = [];
  const re = /\*\*(.+?)\*\*|\[([^\]]+)\]\(([^)]+)\)|`([^`]+)`/g;
  let last = 0;
  let m: RegExpExecArray | null;
  let i = 0;
  while ((m = re.exec(text))) {
    if (m.index > last) out.push(text.slice(last, m.index));
    const key = `${keyBase}-${i++}`;
    if (m[1] !== undefined) out.push(<strong key={key}>{inline(m[1], key)}</strong>);
    else if (m[4] !== undefined) out.push(<code key={key}>{m[4]}</code>);
    else {
      const label = m[2]!;
      const href = m[3]!;
      if (INTERNAL[href]) out.push(<Link key={key} to={INTERNAL[href]!}>{label}</Link>);
      else if (/^https:\/\//.test(href)) out.push(<a key={key} href={href} target="_blank" rel="noopener noreferrer">{label}</a>);
      else out.push(label); // enlace a un archivo que la app no tiene: se deja solo el texto
    }
    last = m.index + m[0].length;
  }
  if (last < text.length) out.push(text.slice(last));
  return out;
}

const cells = (line: string) => line.trim().replace(/^\||\|$/g, '').split('|').map((c) => c.trim());

export function Markdown({ source }: { source: string }) {
  const lines = source.replace(/\r\n/g, '\n').split('\n');
  const blocks: ReactNode[] = [];
  let i = 0;
  let k = 0;
  while (i < lines.length) {
    const line = lines[i]!;
    const key = `b${k++}`;
    if (!line.trim()) { i++; continue; }

    const h = /^(#{1,3})\s+(.*)$/.exec(line);
    if (h) {
      const Tag = (`h${h[1]!.length}`) as 'h1' | 'h2' | 'h3';
      blocks.push(<Tag key={key}>{inline(h[2]!, key)}</Tag>);
      i++; continue;
    }
    if (line.startsWith('>')) {
      const quote: string[] = [];
      while (i < lines.length && lines[i]!.startsWith('>')) quote.push(lines[i++]!.replace(/^>\s?/, ''));
      blocks.push(<blockquote key={key}><p>{inline(quote.join(' '), key)}</p></blockquote>);
      continue;
    }
    if (line.trim().startsWith('|')) {
      const rows: string[][] = [];
      while (i < lines.length && lines[i]!.trim().startsWith('|')) {
        if (!/^\s*\|[\s:|-]+\|\s*$/.test(lines[i]!)) rows.push(cells(lines[i]!));
        i++;
      }
      const [head = [], ...body] = rows;
      blocks.push(
        <div key={key} className="table-scroll">
          <table>
            <thead><tr>{head.map((c, n) => <th key={n} scope="col">{inline(c, `${key}h${n}`)}</th>)}</tr></thead>
            <tbody>{body.map((r, n) => <tr key={n}>{r.map((c, j) => <td key={j}>{inline(c, `${key}r${n}c${j}`)}</td>)}</tr>)}</tbody>
          </table>
        </div>,
      );
      continue;
    }
    if (/^[-*]\s+/.test(line)) {
      const items: string[] = [];
      while (i < lines.length && /^[-*]\s+/.test(lines[i]!)) items.push(lines[i++]!.replace(/^[-*]\s+/, ''));
      blocks.push(<ul key={key}>{items.map((t, n) => <li key={n}>{inline(t, `${key}i${n}`)}</li>)}</ul>);
      continue;
    }
    const para: string[] = [];
    while (i < lines.length && lines[i]!.trim() && !/^(#{1,3}\s|>|\||[-*]\s)/.test(lines[i]!)) para.push(lines[i++]!.trim());
    blocks.push(<p key={key}>{inline(para.join(' '), key)}</p>);
  }
  return <Fragment>{blocks}</Fragment>;
}
