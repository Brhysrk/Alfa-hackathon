import { useCallback, useEffect, useState } from 'react';
import { getApplication, getOffers, getProducts, sameProduct } from '../api/client';
import { navigate } from '../router';
import ApplicationForm from './ApplicationForm';

// Предварительные лимиты нужны только калькулятору «А что если»: без них форма работает, поэтому ошибка не мешает.
function offersFor() {
  return getOffers().catch(() => []);
}

// Адрес /apply/:productId. Параметры в адресе:
//   purpose              цель из каталога;
//   draft=<id>           продолжить уже созданный черновик (правка условий и отправка);
//   amount, term, purpose  перенос условий из прежней заявки («подать новую с теми же параметрами»).
export default function ApplyPage({ productId, query, me }) {
  const draftId = query.get('draft');
  const [state, setState] = useState({ product: null, draft: null, offer: null, error: '' });

  const load = useCallback(() => {
    setState({ product: null, draft: null, offer: null, error: '' });
    return Promise.all([getProducts(), draftId ? getApplication(draftId) : null, offersFor()])
      .then(([list, draft, offers]) => {
        const product = list.find((p) => sameProduct(p.id, draft?.product_id ?? productId));
        if (!product) throw new Error('Такого продукта нет в каталоге');
        if (draft && draft.status !== 'draft') throw new Error('Эту заявку уже отправили: черновик больше нельзя менять');
        setState({ product, draft, offer: offers.find((o) => sameProduct(o.product_id, product.id)) ?? null, error: '' });
      })
      .catch((e) => setState({ product: null, draft: null, offer: null, error: e.message }));
  }, [productId, draftId]);

  useEffect(() => {
    let alive = true;
    Promise.all([getProducts(), draftId ? getApplication(draftId) : null, offersFor()])
      .then(([list, draft, offers]) => {
        const product = list.find((p) => sameProduct(p.id, draft?.product_id ?? productId));
        if (!product) throw new Error('Такого продукта нет в каталоге');
        if (draft && draft.status !== 'draft') throw new Error('Эту заявку уже отправили: черновик больше нельзя менять');
        if (alive) setState({ product, draft, offer: offers.find((o) => sameProduct(o.product_id, product.id)) ?? null, error: '' });
      })
      .catch((e) => alive && setState({ product: null, draft: null, offer: null, error: e.message }));
    return () => {
      alive = false;
    };
  }, [productId, draftId]);

  if (state.error) {
    return (
      <main className="mx-auto max-w-6xl px-4 py-10">
        <p role="alert" className="text-alfa-red-dark">{state.error}</p>
        <div className="mt-4 flex flex-wrap gap-4">
          <button onClick={load} className="rounded-xl px-5 h-11 font-medium bg-alfa-gray-100 hover:bg-alfa-gray-50">
            Повторить
          </button>
          <a href="#/products" className="inline-flex items-center underline">К каталогу кредитов</a>
        </div>
      </main>
    );
  }
  if (!state.product) return <main className="mx-auto max-w-6xl px-4 py-10 text-alfa-gray-500">Загружаем продукт…</main>;
  const carried = {
    amount: Number(query.get('amount')) || null,
    term: Number(query.get('term')) || null,
    purpose: query.get('purpose'),
  };
  return (
    <ApplicationForm
      product={state.product}
      draft={state.draft}
      offer={state.offer}
      initial={carried}
      me={me}
      onBack={() => navigate(state.draft ? `/applications/${encodeURIComponent(state.draft.id)}` : '/products')}
      onSubmitted={(application) => navigate(`/applications/${encodeURIComponent(application.id)}`)}
    />
  );
}
