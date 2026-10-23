import { useEffect, useState } from 'react';
import { getApplication, getProducts, sameProduct } from '../api/client';
import { navigate } from '../router';
import ApplicationStatus from './ApplicationStatus';

// Адрес /applications/:id: загружает заявку с сервера, поэтому экран переживает обновление страницы.
export default function ApplicationPage({ id }) {
  const [state, setState] = useState({ app: null, products: [], error: '' });

  useEffect(() => {
    let alive = true;
    Promise.all([getApplication(id), getProducts().catch(() => [])])
      .then(([app, products]) => alive && setState({ app, products, error: '' }))
      .catch((e) => alive && setState({ app: null, products: [], error: e.status === 404 ? 'Заявка не найдена' : e.message }));
    return () => {
      alive = false;
    };
  }, [id]);

  if (state.error) {
    return (
      <main className="mx-auto max-w-6xl px-4 py-10">
        <p role="alert" className="text-alfa-red-dark">{state.error}</p>
        <a href="#/applications" className="mt-4 inline-block underline">К моим заявкам</a>
      </main>
    );
  }
  if (!state.app) return <main className="mx-auto max-w-6xl px-4 py-10 text-alfa-gray-500">Загружаем заявку…</main>;
  return (
    <ApplicationStatus
      application={state.app}
      productName={state.products.find((p) => sameProduct(p.id, state.app.product_id))?.name}
      onBack={() => navigate('/applications')}
      onProducts={() => navigate('/products')}
    />
  );
}
