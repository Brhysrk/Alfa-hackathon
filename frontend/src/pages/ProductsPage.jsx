import { useEffect, useState } from 'react';
import { getProducts, getMyCompany, listApplications, sameProduct } from '../api/client';
import AssistantDock from '../components/AssistantDock';
import AssistantPanel from '../components/AssistantPanel';
import StatusBadge from '../components/StatusBadge';
import { formatDateTime, formatMonths, formatRub } from '../utils/format';

// Цели клиента. Выбор цели подсвечивает подходящий продукт как «Рекомендуем»
// и передаёт цель в форму заявки, если она есть в product.purposes.
const GOALS = [
  { key: 'stock', label: 'Закупить товар', purpose: 'Закупка товара', productId: 'OBOR' },
  { key: 'equipment', label: 'Купить оборудование', purpose: 'Покупка оборудования', productId: 'INV' },
  { key: 'new-point', label: 'Открыть новую точку', purpose: 'Открытие новой точки', productId: 'INV' },
  { key: 'salary', label: 'Зарплата и аренда', purpose: 'Зарплата сотрудникам', productId: 'OBOR' },
  { key: 'gap', label: 'Кассовый разрыв', purpose: 'Кассовый разрыв', productId: 'OVD' },
  { key: 'urgent', label: 'Срочно и немного', purpose: 'Срочные расходы', productId: 'EXP' },
];

// Экран выбора продукта. onSelect(product, purpose) вызывается по кнопке «Оформить»,
// onOpen(application) открывает уже поданную заявку.
export default function ProductsPage({ onSelect, onOpen }) {
  const [products, setProducts] = useState(null);
  const [error, setError] = useState('');
  const [goal, setGoal] = useState(null);
  // Продукт, который посоветовал ассистент.
  const [aiProductId, setAiProductId] = useState(null);
  // Заявки клиента с сервера: после повторного входа их видно здесь.
  const [applications, setApplications] = useState([]);
  // Демо-компания клиента и её типовая заявка.
  const [company, setCompany] = useState(null);

  function load() {
    setError('');
    setProducts(null);
    getProducts()
      .then(setProducts)
      .catch((e) => setError(e.message));
  }

  useEffect(() => {
    getProducts()
      .then(setProducts)
      .catch((e) => setError(e.message));
    listApplications({ limit: 20 })
      .then(setApplications)
      .catch(() => {});
    getMyCompany()
      .then(setCompany)
      .catch(() => {});
  }, []);

  // Без выбранной цели рекомендуем продукт из типовой заявки компании.
  const recommendedId = goal?.productId ?? aiProductId ?? company?.product_id;
  const productName = (id) => products?.find((p) => sameProduct(p.id, id))?.name ?? id;

  const assistant = (
    <AssistantPanel
      title="Не знаете, что выбрать?"
      subtitle="Опишите задачу своими словами, и ассистент подскажет подходящий кредит"
      placeholder="Ваш вопрос"
      suggestions={['Хочу купить оборудование', 'Нужны деньги срочно', 'Чем отличаются продукты?']}
      context={{ screen: 'products', products }}
      onAnswer={(answer) => {
        if (answer.product_id) {
          setAiProductId(answer.product_id);
          setGoal(null);
        }
      }}
    />
  );

  return (
    <AssistantDock panel={assistant}>
      <main className="mx-auto max-w-6xl px-4 py-10">
        {applications.length > 0 && (
          <MyApplications applications={applications} productName={productName} onOpen={onOpen} />
        )}

        <h1 className="text-3xl font-bold">Выберите кредит</h1>
        <p className="mt-2 text-alfa-gray-500 text-lg">
          Расскажите, на что нужны деньги, и мы подскажем подходящий вариант.
        </p>
        {company && (
          <p className="mt-1 text-alfa-gray-500">
            Компания: <span className="font-medium text-ink">{company.name}</span>, ИНН {company.inn}
          </p>
        )}

        <section className="mt-8">
          <h2 className="font-semibold">На что нужны деньги?</h2>
          <div className="mt-3 flex flex-wrap gap-2">
            {GOALS.map((g) => {
              const active = goal?.key === g.key;
              return (
                <button
                  key={g.key}
                  onClick={() => {
                    setGoal(active ? null : g);
                    setAiProductId(null);
                  }}
                  aria-pressed={active}
                  className={`rounded-full px-5 h-11 font-medium transition ${
                    active ? 'bg-alfa-black text-white' : 'bg-surface hover:bg-alfa-gray-100'
                  }`}
                >
                  {g.label}
                </button>
              );
            })}
          </div>
        </section>


        {error && (
          <div role="alert" className="mt-8 rounded-2xl bg-surface p-6 flex flex-wrap items-center justify-between gap-4">
            <p className="text-alfa-red-dark">{error}</p>
            <button onClick={load} className="rounded-xl px-5 h-11 font-medium bg-alfa-gray-100 hover:bg-alfa-gray-50">
              Повторить
            </button>
          </div>
        )}

        {!error && (
          <div className="mt-8 grid gap-4 md:grid-cols-2 lg:grid-cols-3">
            {products === null
              ? [1, 2, 3].map((i) => <div key={i} className="h-80 rounded-3xl bg-surface animate-pulse" />)
              : sortRecommendedFirst(products, recommendedId).map((product) => (
                  <ProductCard
                    key={product.id}
                    product={product}
                    recommended={sameProduct(product.id, recommendedId)}
                    onSelect={() => onSelect?.(product, purposeFor(product, goal))}
                  />
                ))}
          </div>
        )}

        {products?.length === 0 && (
          <p className="mt-8 text-alfa-gray-500">Сейчас нет доступных продуктов. Загляните позже.</p>
        )}
      </main>
    </AssistantDock>
  );
}

function MyApplications({ applications, productName, onOpen }) {
  return (
    <section className="mb-10">
      <h2 className="text-xl font-bold">Ваши заявки</h2>
      <div className="mt-4 grid gap-3 md:grid-cols-2">
        {applications.map((a) => (
          <button
            key={a.id}
            onClick={() => onOpen?.(a)}
            className="min-w-0 flex items-center justify-between gap-4 rounded-2xl bg-surface p-4 text-left transition hover:shadow-[0_4px_16px_rgba(11,31,53,0.1)]"
          >
            <span className="min-w-0">
              <span className="block font-semibold truncate">{productName(a.product_id)}</span>
              <span className="block text-sm text-alfa-gray-500">
                {formatRub(a.amount)} на {formatMonths(a.term_months)} · {formatDateTime(a.created_at)}
              </span>
            </span>
            <StatusBadge status={a.status} />
          </button>
        ))}
      </div>
    </section>
  );
}

function ProductCard({ product, recommended, onSelect }) {
  const hasAmount = product.min_amount != null && product.max_amount != null;
  const hasTerm = product.min_term_months != null && product.max_term_months != null;

  return (
    <article
      className={`flex flex-col rounded-3xl bg-surface p-6 transition ${
        recommended ? 'ring-2 ring-alfa-red shadow-[0_8px_32px_rgba(239,49,36,0.15)]' : ''
      }`}
    >
      <div className="flex items-start justify-between gap-3 min-h-7">
        {recommended && (
          <span className="rounded-full bg-alfa-red px-3 py-1 text-xs font-semibold text-white">Рекомендуем</span>
        )}
        {product.requires_collateral === false && (
          <span className="ml-auto rounded-full bg-alfa-gray-100 px-3 py-1 text-xs font-medium">Без залога</span>
        )}
        {product.collateral && product.requires_collateral !== false && (
          <span className="ml-auto rounded-full bg-alfa-gray-100 px-3 py-1 text-xs font-medium">Залог {product.collateral}</span>
        )}
      </div>

      <h3 className="mt-4 text-xl font-bold leading-snug">{product.name}</h3>
      {product.description && <p className="mt-2 text-alfa-gray-500">{product.description}</p>}

      <dl className="mt-6 space-y-3">
        {product.rate_from != null && (
          <Row
            label="Ставка"
            value={
              product.rate_to != null
                ? `${formatRate(product.rate_from)}–${formatRate(product.rate_to)} %`
                : `от ${formatRate(product.rate_from)} %`
            }
          />
        )}
        {hasAmount && (
          <Row label="Сумма" value={`${formatMoney(product.min_amount)} – ${formatMoney(product.max_amount)}`} />
        )}
        {hasTerm && (
          <Row
            label="Срок"
            value={
              product.min_term_months === product.max_term_months
                ? formatMonths(product.max_term_months)
                : `${product.min_term_months} – ${formatMonths(product.max_term_months)}`
            }
          />
        )}
        {product.min_business_age_months != null && (
          <Row label="Бизнесу не меньше" value={formatMonths(product.min_business_age_months)} />
        )}
      </dl>

      {product.purposes?.length > 0 && (
        <p className="mt-4 text-sm text-alfa-gray-500">Подходит для: {product.purposes.join(', ').toLowerCase()}</p>
      )}

      <div className="mt-auto pt-6">
        <button
          onClick={onSelect}
          className={`w-full h-12 rounded-2xl font-semibold transition ${
            recommended
              ? 'bg-alfa-red text-white hover:bg-alfa-red-dark'
              : 'bg-alfa-gray-100 hover:bg-alfa-gray-50'
          }`}
        >
          Оформить
        </button>
      </div>
    </article>
  );
}

function Row({ label, value }) {
  return (
    <div className="flex justify-between gap-4">
      <dt className="text-alfa-gray-500">{label}</dt>
      <dd className="font-semibold text-right">{value}</dd>
    </div>
  );
}

function sortRecommendedFirst(products, recommendedId) {
  if (!recommendedId) return products;
  return [...products].sort((a, b) => sameProduct(b.id, recommendedId) - sameProduct(a.id, recommendedId));
}

function purposeFor(product, goal) {
  if (!goal?.purpose) return null;
  return product.purposes?.includes(goal.purpose) ? goal.purpose : null;
}

// amount приходит строкой ("300000.00"), показываем «300 тыс. ₽» или «10 млн ₽».
function formatMoney(value) {
  const n = Number(value);
  if (n >= 1_000_000) return `${(n / 1_000_000).toLocaleString('ru-RU', { maximumFractionDigits: 1 })} млн ₽`;
  if (n >= 1000) return `${(n / 1000).toLocaleString('ru-RU', { maximumFractionDigits: 0 })} тыс. ₽`;
  return `${n.toLocaleString('ru-RU')} ₽`;
}

function formatRate(rate) {
  return Number(rate).toLocaleString('ru-RU', { maximumFractionDigits: 2 });
}
