// Маршруты в адресе (#/applications/123): после обновления страницы открывается тот же экран,
// а кнопка «Назад» в браузере работает как ожидается. Без библиотек: приложению хватает хеша.
import { useEffect, useState } from 'react';

function read() {
  const raw = window.location.hash.replace(/^#/, '') || '/';
  const [path, query = ''] = raw.split('?');
  return { path: path || '/', query: new URLSearchParams(query) };
}

export function useRoute() {
  const [route, setRoute] = useState(read);
  useEffect(() => {
    const onChange = () => {
      setRoute(read());
      window.scrollTo(0, 0);
    };
    window.addEventListener('hashchange', onChange);
    return () => window.removeEventListener('hashchange', onChange);
  }, []);
  return route;
}

export function navigate(path, { replace = false } = {}) {
  if (replace) window.location.replace(`#${path}`);
  else window.location.hash = path;
}

// Адрес вида /applications/100% в хеше приходит как есть: decodeURIComponent бросает URIError.
// Тогда оставляем сегмент без разбора, экран покажет «не найдено», а не упадёт.
function decode(segment) {
  try {
    return decodeURIComponent(segment);
  } catch {
    return segment;
  }
}

// match('/applications/42', '/applications/:id') -> { id: '42' }, иначе null.
export function match(path, pattern) {
  const a = path.split('/').filter(Boolean);
  const b = pattern.split('/').filter(Boolean);
  if (a.length !== b.length) return null;
  const params = {};
  for (let i = 0; i < b.length; i++) {
    if (b[i].startsWith(':')) params[b[i].slice(1)] = decode(a[i]);
    else if (a[i] !== b[i]) return null;
  }
  return params;
}
