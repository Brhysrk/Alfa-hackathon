import { useEffect, useRef, useState } from 'react';
import { bankListApplications } from '../../api/client';
import StatusBadge, { GradeBadge } from '../../components/StatusBadge';
import { formatDateTime, formatMonths, formatRub } from '../../utils/format';
import { loadRange } from '../../utils/pagination';

const POLL_MS = 3000;
const PAGE = 20; // за один запрос; дальше «Показать ещё»
const MAX_PAGE = 100; // предел limit на сервере

const TABS = [
  { key: 'review', label: 'Ждут решения', statuses: ['manual_review'] },
  { key: 'progress', label: 'В обработке', statuses: ['submitted', 'checking', 'enrichment', 'scoring', 'scored'] },
  { key: 'client', label: 'Ждут клиента', statuses: ['approved', 'counter_offer', 'info_requested', 'signing'] },
  { key: 'done', label: 'Завершены', statuses: ['issued', 'rejected', 'cancelled'] },
  { key: 'all', label: 'Все', statuses: null },
];

// Очередь заявок для сотрудника. onOpen(id) открывает карточку заявки.
// Фильтр по вкладке выполняет сервер (status=…), список подгружается порциями: заявок могут быть сотни.
export default function BankQueuePage({ products = {}, onOpen }) {
  const [tab, setTab] = useState('review');
  const [waiting, setWaiting] = useState(null); // сколько заявок ждут решения: счётчик вкладки

  useEffect(() => {
    let alive = true;
    let timer;
    async function tick() {
      try {
        const list = await bankListApplications({ status: 'manual_review', limit: MAX_PAGE });
        if (alive) setWaiting(list.length);
      } catch {
        // счётчик необязателен: ошибку покажет список
      }
      if (alive) timer = setTimeout(tick, POLL_MS);
    }
    tick();
    return () => {
      alive = false;
      clearTimeout(timer);
    };
  }, []);

  const current = TABS.find((t) => t.key === tab);

  return (
    <main className="mx-auto max-w-6xl px-4 py-10">
      <h1 className="text-3xl font-bold">Заявки клиентов</h1>
      <p className="mt-2 text-alfa-gray-500 text-lg">
        Заявки с пограничным скорингом попадают на ручной разбор. Решение по ним принимаете вы.
      </p>

      <div className="mt-8 flex flex-wrap gap-2" role="tablist">
        {TABS.map((t) => {
          const active = t.key === tab;
          return (
            <button
              key={t.key}
              role="tab"
              aria-selected={active}
              onClick={() => setTab(t.key)}
              className={`rounded-full px-5 h-11 font-medium transition ${
                active ? 'bg-alfa-black text-white' : 'bg-surface hover:bg-alfa-gray-100'
              }`}
            >
              {t.label}
              {t.key === 'review' && waiting !== null && (
                <span className={`ml-2 rounded-full px-2 py-0.5 text-xs ${waiting > 0 ? 'bg-alfa-red text-white' : active ? 'bg-white/20' : 'bg-alfa-gray-100'}`}>
                  {waiting >= MAX_PAGE ? `${MAX_PAGE}+` : waiting}
                </span>
              )}
            </button>
          );
        })}
      </div>

      <QueueList key={tab} tab={current} products={products} onOpen={onOpen} />
    </main>
  );
}

function QueueList({ tab, products, onOpen }) {
  const [state, setState] = useState({ items: null, more: false, error: '' });
  const [loadingMore, setLoadingMore] = useState(false);
  const loaded = useRef(0);
  const status = tab.statuses ? tab.statuses.join(',') : undefined;

  useEffect(() => {
    let alive = true;
    let timer;
    let first = true;
    // Каждый опрос заново читает всю уже открытую часть списка (первые N заявок, несколькими запросами, если N больше
    // предела сервера): решённая заявка уходит из вкладки, новая появляется сверху, открытые страницы не сворачиваются.
    async function tick() {
      try {
        const count = first ? PAGE : Math.max(PAGE, loaded.current);
        const list = await loadRange((page) => bankListApplications({ status, ...page }), count);
        if (alive) {
          loaded.current = list.length;
          setState({ items: list, more: list.length === count, error: '' });
          first = false;
        }
      } catch (e) {
        if (alive) setState((prev) => ({ ...prev, error: e.message }));
      }
      if (alive) timer = setTimeout(tick, POLL_MS);
    }
    tick();
    return () => {
      alive = false;
      clearTimeout(timer);
    };
  }, [status]);

  async function showMore() {
    setLoadingMore(true);
    try {
      const next = await bankListApplications({ status, limit: PAGE, offset: state.items.length });
      setState((prev) => {
        const known = new Set(prev.items.map((a) => a.id));
        const items = [...prev.items, ...next.filter((a) => !known.has(a.id))];
        loaded.current = items.length;
        return { items, more: next.length === PAGE, error: '' };
      });
    } catch (e) {
      setState((prev) => ({ ...prev, error: e.message }));
    } finally {
      setLoadingMore(false);
    }
  }

  const { items, more, error } = state;
  return (
    <>
      {error && (
        <p role="alert" className="mt-6 rounded-xl bg-alfa-red/10 px-4 py-3 text-sm text-alfa-red-dark">
          {error}
        </p>
      )}

      <section className="mt-6 rounded-3xl bg-surface overflow-hidden">
        {items === null ? (
          <div className="p-6 space-y-3">
            {[1, 2, 3].map((i) => (
              <div key={i} className="h-12 rounded-xl bg-alfa-gray-50 animate-pulse" />
            ))}
          </div>
        ) : items.length === 0 ? (
          <div className="p-10 text-center">
            <p className="font-semibold">Здесь пока пусто</p>
            <p className="mt-1 text-alfa-gray-500">
              {tab.key === 'review'
                ? 'Заявок на ручном разборе нет. Для проверки войдите в другой вкладке как demo06 (ИП Иванова) или demo11 (ООО «Кофеин») и отправьте заявку.'
                : 'Заявок в этом разделе нет.'}
            </p>
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[760px] text-left">
              <thead className="text-sm text-alfa-gray-500 border-b border-alfa-gray-100">
                <tr>
                  <th className="px-6 py-3 font-medium">Клиент</th>
                  <th className="px-3 py-3 font-medium">Продукт</th>
                  <th className="px-3 py-3 font-medium text-right">Сумма и срок</th>
                  <th className="px-3 py-3 font-medium text-center">Грейд</th>
                  <th className="px-3 py-3 font-medium">Статус</th>
                  <th className="px-6 py-3 font-medium text-right">Обновлена</th>
                </tr>
              </thead>
              <tbody>
                {items.map((a) => (
                  <tr
                    key={a.id}
                    onClick={() => onOpen(a.id)}
                    className="border-b border-alfa-gray-100 last:border-0 cursor-pointer hover:bg-alfa-gray-50 transition"
                  >
                    <td className="px-6 py-4">
                      <button
                        onClick={(e) => {
                          e.stopPropagation();
                          onOpen(a.id);
                        }}
                        className="font-semibold text-left hover:underline"
                      >
                        {a.client_name || 'Клиент'}
                      </button>
                      <p className="text-sm text-alfa-gray-500">
                        {a.id} · ИНН {a.inn}
                      </p>
                    </td>
                    <td className="px-3 py-4 text-sm">{products[a.product_id]?.name || a.product_id}</td>
                    <td className="px-3 py-4 text-right whitespace-nowrap">
                      <p className="font-semibold">{formatRub(a.amount)}</p>
                      <p className="text-sm text-alfa-gray-500">{formatMonths(a.term_months)}</p>
                    </td>
                    <td className="px-3 py-4 text-center">
                      <GradeBadge grade={a.grade} />
                    </td>
                    <td className="px-3 py-4">
                      <StatusBadge status={a.status} bank />
                    </td>
                    <td className="px-6 py-4 text-right text-sm text-alfa-gray-500 whitespace-nowrap">
                      {formatDateTime(a.updated_at)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      {more && (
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
  );
}
