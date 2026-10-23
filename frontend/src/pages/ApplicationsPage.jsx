import { useEffect, useState } from 'react';
import { getProducts, listApplications, sameProduct } from '../api/client';
import StatusBadge from '../components/StatusBadge';
import { navigate } from '../router';
import { formatDateTime, formatMonths, formatRub } from '../utils/format';

// Главная клиента: все его заявки с сервера и подсказка, что делать дальше по каждой.
export default function ApplicationsPage({ company }) {
  const [state, setState] = useState({ applications: null, products: [], error: '' });

  useEffect(() => {
    let alive = true;
    Promise.all([listApplications({ limit: 50 }), getProducts().catch(() => [])])
      .then(([applications, products]) => alive && setState({ applications, products, error: '' }))
      .catch((e) => alive && setState({ applications: null, products: [], error: e.message }));
    return () => {
      alive = false;
    };
  }, []);

  const productName = (id) => state.products.find((p) => sameProduct(p.id, id))?.name ?? id;

  return (
    <main className="mx-auto max-w-6xl px-4 py-10">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-3xl font-bold">Мои заявки</h1>
          {company && (
            <p className="mt-2 text-alfa-gray-500 text-lg">
              {company.name}, ИНН {company.inn}
            </p>
          )}
        </div>
        <button
          onClick={() => navigate('/products')}
          className="rounded-2xl bg-alfa-red text-white font-semibold px-6 h-14 transition hover:bg-alfa-red-dark"
        >
          Подобрать кредит
        </button>
      </div>

      {state.error && (
        <p role="alert" className="mt-8 rounded-2xl bg-surface p-6 text-alfa-red-dark">
          {state.error}
        </p>
      )}

      {!state.error && state.applications === null && <div className="mt-8 h-32 rounded-3xl bg-surface animate-pulse" />}

      {state.applications?.length === 0 && (
        <section className="mt-8 rounded-3xl bg-surface p-8">
          <h2 className="text-xl font-bold">Заявок пока нет</h2>
          <p className="mt-2 text-alfa-gray-500">Выберите кредит, мы покажем ориентировочный лимит и поможем заполнить заявку.</p>
        </section>
      )}

      {state.applications?.length > 0 && (
        <ul className="mt-8 grid gap-3">
          {state.applications.map((a) => (
            <li key={a.id}>
              <button
                onClick={() => navigate(`/applications/${encodeURIComponent(a.id)}`)}
                className="w-full flex flex-wrap items-center justify-between gap-4 rounded-2xl bg-surface p-5 text-left transition hover:shadow-[0_4px_16px_rgba(11,31,53,0.1)]"
              >
                <span className="min-w-0">
                  <span className="block font-semibold truncate">{productName(a.product_id)}</span>
                  <span className="block text-sm text-alfa-gray-500">
                    {formatRub(a.amount)} на {formatMonths(a.term_months)} · {formatDateTime(a.created_at)}
                  </span>
                  <span className="block mt-1 text-sm">{NEXT_HINTS[a.next_action] ?? ''}</span>
                </span>
                <StatusBadge status={a.status} />
              </button>
            </li>
          ))}
        </ul>
      )}
    </main>
  );
}

// next_action с сервера: что клиенту сделать дальше.
const NEXT_HINTS = {
  submit: 'Заявка не отправлена: откройте её и отправьте',
  wait_check: 'Проверяем заявку, обновлять страницу не нужно',
  retry_check: 'Проверка остановилась, откройте заявку и повторите её',
  accept_or_decline: 'Нужно принять или отклонить предложение банка',
  provide_info: 'Банку нужны дополнительные данные',
  wait_review: 'Заявку смотрит кредитный специалист',
  sign: 'Осталось подписать договор',
};
