import { useEffect } from 'react';
import { appUrl } from './appUrl';
import { routeMetaFor, SITE_NAME } from './routeMeta';

function setTag(attr: 'name' | 'property', key: string, content: string) {
  let el = document.head.querySelector<HTMLMetaElement>(`meta[${attr}="${key}"]`);
  if (!el) {
    el = document.createElement('meta');
    el.setAttribute(attr, key);
    document.head.appendChild(el);
  }
  el.setAttribute('content', content);
}

function setCanonical(href: string) {
  let el = document.head.querySelector<HTMLLinkElement>('link[rel="canonical"]');
  if (!el) {
    el = document.createElement('link');
    el.rel = 'canonical';
    document.head.appendChild(el);
  }
  el.href = href;
}

/** Cambia título, descripción, robots, canonical y Open Graph de la página que se está viendo. */
export function useRouteMeta(pathname: string) {
  useEffect(() => {
    const meta = routeMetaFor(pathname);
    const title = `${meta.title} · ${SITE_NAME}`;
    const url = `${appUrl()}${pathname}`;
    document.title = title;
    setTag('name', 'description', meta.description);
    setTag('name', 'robots', meta.noindex ? 'noindex, nofollow' : 'index, follow');
    setCanonical(url);
    setTag('property', 'og:title', title);
    setTag('property', 'og:description', meta.description);
    setTag('property', 'og:type', 'website');
    setTag('property', 'og:site_name', SITE_NAME);
    setTag('property', 'og:locale', 'es_CO');
    setTag('property', 'og:url', url);
  }, [pathname]);
}
