import { useCallback, useEffect, useState } from 'react';
import { getApplication, getProducts, sameProduct } from '../api/client';
import { navigate } from '../router';
import ApplicationStatus from './ApplicationStatus';

// Адрес /applications/:id: загружает заявку с сервера, поэтому экран переживает обновление страницы.
export default function ApplicationPage({ id, me }) {
  const [state, setState] = useState({ app: null, products: [], error: '', notFound: false });

  const load = useCallback(() => {
    setState((prev) => ({ ...prev, error: '' }));
    return Promise.all([getApplication(id), getProducts().catch(() => [])])
      .then(([app, products]) => setState({ app, products, error: '', notFound: false }))
      .catch((e) => setState({ app: null, products: [], error: e.status === 404 ? 'Заявка не найдена' : e.message, notFound: e.status === 404 }));
  }, [id]);

  useEffect(() => {
    let alive = true;
    Promise.all([getApplication(id), getProducts().catch(() => [])])
      .then(([app, products]) => alive && setState({ app, products, error: '', notFound: false }))
      .catch((e) => alive && setState({ app: null, products: [], error: e.status === 404 ? 'Заявка не найдена' : e.message, notFound: e.status === 404 }));
    return () => {
      alive = false;
    };
  }, [id]);

  if (state.error) {
    return (
      <main className="mx-auto max-w-6xl px-4 py-10">
        <p role="alert" className="text-alfa-red-dark">{state.error}</p>
        <div className="mt-4 flex flex-wrap gap-4">
          {!state.notFound && (
            <button onClick={load} className="rounded-xl px-5 h-11 font-medium bg-alfa-gray-100 hover:bg-alfa-gray-50">
              Повторить
            </button>
          )}
          <a href="#/applications" className="inline-flex items-center underline">К моим заявкам</a>
        </div>
      </main>
    );
  }
  if (!state.app) return <main className="mx-auto max-w-6xl px-4 py-10 text-alfa-gray-500">Загружаем заявку…</main>;
  const product = state.products.find((p) => sameProduct(p.id, state.app.product_id));
  return (
    <ApplicationStatus
      application={state.app}
      productName={product?.name}
      product={product}
      consentText={me?.consents?.bki_request?.text}
      onBack={() => navigate('/applications')}
      onProducts={() => navigate('/products')}
    />
  );
}
