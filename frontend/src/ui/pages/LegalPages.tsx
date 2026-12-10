import ayuda from '../../../../docs/AYUDA.md?raw';
import privacidad from '../../../../docs/legal/politica-de-privacidad.md?raw';
import terminos from '../../../../docs/legal/terminos-y-condiciones.md?raw';
import { Markdown } from '@/ui/lib/markdown';
import s from './LegalPages.module.css';

/** Los textos viven en docs/ (una sola fuente): aquí solo se muestran. */
function Doc({ source }: { source: string }) {
  return (
    <article className={`container ${s.doc}`}>
      <Markdown source={source} />
    </article>
  );
}

export const HelpPage = () => <Doc source={ayuda} />;
export const PrivacyPage = () => <Doc source={privacidad} />;
export const TermsPage = () => <Doc source={terminos} />;
