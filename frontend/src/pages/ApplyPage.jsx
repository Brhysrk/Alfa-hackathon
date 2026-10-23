import { useEffect, useState } from 'react';
import { getProducts, sameProduct } from '../api/client';
import { navigate } from '../router';
import ApplicationForm from './ApplicationForm';

// Адрес /apply/:productId: загружает каталог, находит продукт и открывает форму заявки.
export default function ApplyPage({ productId, purpose, me }) {
  const [state, setState] = useState({ product: null, error: '' });

  useEffect(() => {
    let alive = true;
    getProducts()
      .then((list) => {
        const product = list.find((p) => sameProduct(p.id, productId));
        if (alive) setState({ product, error: product ? '' : 'Такого продукта нет в каталоге' });
      })
      .catch((e) => alive && setState({ product: null, error: e.message }));
    return () => {
      alive = false;
    };
  }, [productId]);

  if (state.error) {
    return (
      <main className="mx-auto max-w-6xl px-4 py-10">
        <p role="alert" className="text-alfa-red-dark">{state.error}</p>
        <a href="#/products" className="mt-4 inline-block underline">К каталогу кредитов</a>
      </main>
    );
  }
  if (!state.product) return <main className="mx-auto max-w-6xl px-4 py-10 text-alfa-gray-500">Загружаем продукт…</main>;
  return (
    <ApplicationForm
      product={state.product}
      purpose={purpose}
      me={me}
      onBack={() => navigate('/products')}
      onSubmitted={(application) => navigate(`/applications/${encodeURIComponent(application.id)}`)}
    />
  );
}
