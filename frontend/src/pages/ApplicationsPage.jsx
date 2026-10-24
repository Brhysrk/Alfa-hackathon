import { useCallback, useEffect, useRef, useState } from 'react';
import { getProducts, listApplications, sameProduct } from '../api/client';
import { shouldPoll } from '../api/statuses';
import StatusBadge from '../components/StatusBadge';
import { navigate } from '../router';
import { formatDateTime, formatMonths, formatRub } from '../utils/format';

const PAGE = 20; // столько заявок сервер отдаёт за раз, дальше «Показать ещё»
const MAX_PAGE = 100; // предел limit на сервере
const POLL_MS = 4000;

// Свежая первая страница поверх уже загруженных: заявки с тем же id обновляются на месте, остальные остаются.
function merge(current, fresh) {
  const ids = new Set(fresh.map((a) => a.id));
  return [...fresh, ...current.filter((a) => !ids.has(a.id))].sort((a, b) => b.created_at.localeCompare(a.created_at));
}

// Главная клиента: заявки с сервера порциями и подсказка, что делать дальше по каждой.
// Пока есть заявки в обработке, список сам обновляется.
export default function ApplicationsPage({ company }) {
  const [state, setState] = useState({ applications: null, more: false, error: '' });
  const [products, setProducts] = useState([]);
  const [loadingMore, setLoadingMore] = useState(false);
  const [refreshError, setRefreshError] = useState('');
  const loaded = useRef(0);

  const loadFirst = useCallback(() => {
    return listApplications({ limit: PAGE })
      .then((list) => {
        loaded.current = list.length;
        setState({ applications: list, more: list.length === PAGE, error: '' });
      })
      .catch((e) => setState({ applications: null, more: false, error: e.message }));
  }, []);

  useEffect(() => {
    let alive = true;
    listApplications({ limit: PAGE })
      .then((list) => {
        if (!alive) return;
        loaded.current = list.length;
        setState({ applications: list, more: list.length === PAGE, error: '' });
      })
      .catch((e) => alive && setState({ applications: null, more: false, error: e.message }));
    getProducts()
      .then((list) => alive && setProducts(list))
      .catch(() => {});
    return () => {
      alive = false;
    };
  }, []);

  // Опрос: следующий запрос стартует после ответа на предыдущий, поэтому медленный ответ не обгонит новый.
  const active = state.applications?.some(shouldPoll) ?? false;
  useEffect(() => {
    if (!active) return;
    let alive = true;
    let timer;
    async function tick() {
      try {
        const fresh = await listApplications({ limit: Math.min(MAX_PAGE, Math.max(PAGE, loaded.current)) });
        if (alive) {
          setRefreshError('');
          setState((prev) => {
            const applications = merge(prev.applications ?? [], fresh);
            loaded.current = applications.length;
            return { ...prev, applications };
          });
        }
      } catch (e) {
        if (alive) setRefreshError(e.message);
      }
      if (alive) timer = setTimeout(tick, POLL_MS);
    }
    timer = setTimeout(tick, POLL_MS);
    return () => {
      alive = false;
      clearTimeout(timer);
    };
  }, [active]);

  async function showMore() {
    setLoadingMore(true);
    try {
      const next = await listApplications({ limit: PAGE, offset: state.applications.length });
      loaded.current += next.length;
      setState((prev) => ({ ...prev, applications: merge(prev.applications, next), more: next.length === PAGE }));
      setRefreshError('');
    } catch (e) {
      setRefreshError(e.message);
    } finally {
      setLoadingMore(false);
    }
  }

  const productName = (id) => products.find((p) => sameProduct(p.id, id))?.name ?? id;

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
        <div role="alert" className="mt-8 rounded-2xl bg-surface p-6 flex flex-wrap items-center justify-between gap-4">
          <p className="text-alfa-red-dark">{state.error}</p>
          <button onClick={loadFirst} className="rounded-xl px-5 h-11 font-medium bg-alfa-gray-100 hover:bg-alfa-gray-50">
            Повторить
          </button>
        </div>
      )}

      {!state.error && state.applications === null && <div className="mt-8 h-32 rounded-3xl bg-surface animate-pulse" />}

      {state.applications?.length === 0 && (
        <section className="mt-8 rounded-3xl bg-surface p-8">
          <h2 className="text-xl font-bold">Заявок пока нет</h2>
          <p className="mt-2 text-alfa-gray-500">Выберите кредит, мы покажем ориентировочный лимит и поможем заполнить заявку.</p>
        </section>
      )}

      {state.applications?.length > 0 && (
        <>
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
                    <span className="block mt-1 text-sm">{hintFor(a)}</span>
                  </span>
                  <StatusBadge status={a.status} />
                </button>
              </li>
            ))}
          </ul>
          {refreshError && (
            <p role="alert" className="mt-4 rounded-xl bg-alfa-red/10 px-4 py-3 text-sm text-alfa-red-dark">
              {refreshError}. Список обновится, когда связь восстановится
            </p>
          )}
          {state.more && (
            <div className="mt-6 text-center">
              <button
                onClick={showMore}
                disabled={loadingMore}
                className="rounded-2xl bg-surface px-8 h-12 font-semibold transition hover:bg-alfa-gray-100 disabled:opacity-60"
              >
                {loadingMore ? 'Загружаем…' : 'Показать ещё'}
              </button>
            </div>
          )}
        </>
      )}
    </main>
  );
}

// next_action с сервера: что клиенту сделать дальше. Заявке без согласия (создана до версии 0.5) нужен отдельный шаг.
const NEXT_HINTS = {
  submit: 'Заявка не отправлена: откройте её и отправьте',
  wait_check: 'Проверяем заявку, обновлять страницу не нужно',
  retry_check: 'Проверка остановилась, откройте заявку и повторите её',
  accept_or_decline: 'Нужно принять или отклонить предложение банка',
  provide_info: 'Банку нужны дополнительные данные',
  wait_review: 'Заявку смотрит кредитный специалист',
  sign: 'Осталось подписать договор',
};

function hintFor(a) {
  if (a.consent_required && ['manual_review', 'approved', 'counter_offer'].includes(a.status)) {
    return 'Заявка создана в прошлой версии: откройте её и подтвердите согласие, чтобы обновить условия';
  }
  return NEXT_HINTS[a.next_action] ?? '';
}
