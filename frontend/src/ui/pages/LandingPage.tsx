import { useEffect, useState, type FormEvent } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { useRepositories } from '@/application/RepositoriesContext';
import { useAsync } from '@/application/useAsync';
import { useCatalog } from '@/application/useCatalog';
import { Flyer } from '@/ui/components/Flyer';
import { ButtonLink } from '@/ui/components/controls';
import { whenIdle } from '@/ui/lib/idle';
import s from './LandingPage.module.css';

const STEPS = [
  { title: 'Publicas lo que necesitas', text: 'Materia, tema, fecha, lugar y cuánto puedes pagar por la sesión completa.' },
  { title: 'Los tutores se postulan', text: 'Cada postulación acepta tus condiciones tal como las escribiste. Nada de regatear horarios.' },
  { title: 'Eliges a uno', text: 'Lees por qué cada persona cree que puede ayudarte y escoges.' },
  { title: 'Queda agendada', text: 'Antes de confirmar revisamos que ninguno de los dos tenga otra tutoría a esa hora.' },
];

export function LandingPage() {
  const { posts } = useRepositories();
  const { categories, subjects } = useCatalog();
  // Una solicitud y una oferta de muestra: la primera de cada tipo en la cartelera (una fila de cada una).
  const { data: firstRequest } = useAsync(() => posts.listPage({ type: 'REQUEST' }, 1, 1), [posts]);
  const { data: firstOffer } = useAsync(() => posts.listPage({ type: 'OFFER' }, 1, 1), [posts]);
  const [q, setQ] = useState('');
  const navigate = useNavigate();

  // Mientras la persona lee la portada, se descarga el código de las dos pantallas que suele abrir
  // después. Solo es código: los datos de la cartelera ya los pide esta página (posts.listPage).
  useEffect(() => whenIdle(() => {
    void import('@/ui/pages/BoardPage');
    void import('@/ui/pages/TutorsPage');
  }), []);

  const onSearch = (e: FormEvent) => {
    e.preventDefault();
    navigate(q.trim() ? `/cartelera?q=${encodeURIComponent(q.trim())}` : '/cartelera');
  };

  // Una solicitud y una oferta: se ven los dos tipos de papel.
  const featured = [firstRequest?.results[0], firstOffer?.results[0]].filter(Boolean);

  return (
    <>
      <section className={s.hero}>
        <div className={`container ${s.heroGrid}`}>
          <div className={s.copy}>
            <h1 className={s.headline}>
              Lo que no entiendes, alguien en la Nacional ya lo domina.
            </h1>
            <p className={s.lede}>
              Pide ayuda con una materia u ofrece lo que sabes. Con tu cuenta @unal.edu.co haces las dos cosas.
            </p>
            <form className={s.search} role="search" onSubmit={onSearch}>
              <label htmlFor="hero-q" className="visually-hidden">Buscar en la cartelera</label>
              <input
                id="hero-q" value={q} onChange={(e) => setQ(e.target.value)}
                placeholder="Cálculo integral, guitarra, R…" autoComplete="off"
              />
              <button type="submit">Buscar</button>
            </form>
            <div className={s.ctas}>
              <ButtonLink to="/publicar?tipo=solicitud" tone="primary">Pedir una tutoría</ButtonLink>
              <ButtonLink to="/publicar?tipo=oferta" tone="ghost">Ofrecer una clase</ButtonLink>
            </div>
          </div>

          <div className={s.board} aria-label="Algunas publicaciones de la cartelera">
            {featured.map((p, i) => (
              <div key={p!.id} className={s[`slot${i}`]}>
                <Flyer post={p!} />
              </div>
            ))}
          </div>
        </div>
      </section>

      <section className={`container ${s.section}`} aria-labelledby="como-funciona">
        <h2 id="como-funciona" className={s.h2}>Cómo funciona una solicitud</h2>
        <ol className={s.steps}>
          {STEPS.map((st, i) => (
            <li key={st.title}>
              <span className={s.stepNo} aria-hidden="true">{i + 1}</span>
              <h3>{st.title}</h3>
              <p>{st.text}</p>
            </li>
          ))}
        </ol>
        <p className={s.aside}>
          ¿Ya sabes con quién quieres estudiar? <Link to="/tutores">Busca al tutor</Link> y pídele la tutoría en una de sus franjas libres.
          ¿Eres tutor y prefieres una clase grupal? Publica una oferta con cupo y la gente se inscribe.
        </p>
      </section>

      <section className={`container ${s.section}`} aria-labelledby="areas">
        <h2 id="areas" className={s.h2}>Qué se enseña aquí</h2>
        <div className={s.areas}>
          {categories.map((c) => (
            <div key={c.id} className={s.area}>
              <h3>{c.name}</h3>
              <ul>
                {subjects.filter((x) => x.categoryId === c.id).map((x) => (
                  <li key={x.id}><Link to={`/cartelera?materia=${x.id}`}>{x.name}</Link></li>
                ))}
              </ul>
            </div>
          ))}
        </div>
      </section>
    </>
  );
}
