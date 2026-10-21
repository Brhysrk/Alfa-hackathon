import { useEffect, useState } from 'react';
import { bankGetApplication, bankDecide, fieldErrors, USE_MOCKS } from '../../api/client';
import { STAGES, statusLabel } from '../../api/statuses';
import StatusBadge, { GradeBadge } from '../../components/StatusBadge';
import { formatDateTime, formatMonths, formatRate, formatRub, formatTime, monthlyPayment } from '../../utils/format';

const POLL_MS = 3000;

// Подписи и проверки для полей обогащения. Незнакомые поля показываются как есть.
const SOURCES = [
  {
    key: 'egrul',
    title: 'ЕГРЮЛ / ЕГРИП',
    fields: {
      status: ['Статус', (v) => ({ active: 'Действующая', liquidating: 'В процессе ликвидации' })[v] || v, (v) => !['active', 'Действует'].includes(v)],
      registered_at: ['Дата регистрации', (v) => new Date(v).toLocaleDateString('ru-RU'), (v) => monthsSince(v) < 6],
      okved: ['Основной ОКВЭД'],
      region: ['Регион'],
      liquidation: ['Ликвидация', (v) => (v ? 'Да' : 'Нет'), (v) => v === true],
    },
  },
  {
    key: 'fns',
    title: 'ФНС «Прозрачный бизнес»',
    fields: {
      revenue_last_year: ['Выручка за год', formatRub],
      tax_debt: ['Налоговая задолженность', formatRub, (v) => Number(v) > 0],
      employees: ['Сотрудников'],
    },
  },
  {
    key: 'bki',
    title: 'Бюро кредитных историй',
    fields: {
      active_loans: ['Действующих кредитов'],
      overdue_days_max: ['Макс. просрочка, дней', (v) => v, (v) => Number(v) > 0],
      requests_30d: ['Запросов за 30 дней', (v) => v, (v) => Number(v) >= 5],
    },
  },
];

// Поля, которые сотрудник может запросить у клиента. Настоящий бэк принимает три вида дозапроса:
// подтверждение выписки, подтверждение отчётности и уточнённую выручку.
const REAL_INFO_FIELDS = [
  { key: 'has_bank_statement', label: 'Выписка по расчётному счёту за 12 месяцев', type: 'boolean' },
  { key: 'has_financial_statements', label: 'Бухгалтерская отчётность', type: 'boolean' },
  { key: 'declared_revenue', label: 'Уточнённая годовая выручка, ₽', type: 'number' },
];
const MOCK_INFO_FIELDS = [
  { key: 'monthly_revenue', label: 'Средняя выручка в месяц, ₽', type: 'number' },
  { key: 'bank_statement', label: 'Выписка по расчётному счёту за 6 месяцев', type: 'file' },
  { key: 'collateral', label: 'Описание залога или поручителя', type: 'text' },
  { key: 'contracts', label: 'Договоры с крупными покупателями', type: 'file' },
];
const INFO_FIELDS = USE_MOCKS ? MOCK_INFO_FIELDS : REAL_INFO_FIELDS;

const OUTCOMES = [
  { key: 'approved', label: 'Одобрить' },
  { key: 'counter_offer', label: 'Встречное' },
  { key: 'info_requested', label: 'Дозапрос' },
  { key: 'rejected', label: 'Отказать' },
];

// Шаблоны причин для клиента: сотрудник правит их под конкретную заявку.
const REASON_TEMPLATES = {
  approved: 'Стабильная выручка и отсутствие просрочек позволяют одобрить кредит',
  counter_offer: 'Кредитная история пока небольшая, поэтому можем выдать меньшую сумму на больший срок',
  info_requested: 'Чтобы принять решение, нам нужно подтвердить выручку',
  rejected: 'Финансовые показатели пока не позволяют выдать кредит на этих условиях',
};

// Карточка заявки для сотрудника банка.
export default function BankApplicationPage({ id, products = {}, onBack }) {
  const [app, setApp] = useState(null);
  const [error, setError] = useState('');

  useEffect(() => {
    let alive = true;
    async function load() {
      try {
        const data = await bankGetApplication(id);
        if (alive) {
          setApp(data);
          setError('');
        }
      } catch (e) {
        if (alive) setError(e.message);
      }
    }
    load();
    // Опрашиваем всегда: клиент в это время может ответить на дозапрос или принять предложение.
    const timer = setInterval(load, POLL_MS);
    return () => {
      alive = false;
      clearInterval(timer);
    };
  }, [id]);

  if (!app) {
    return (
      <main className="mx-auto max-w-6xl px-4 py-10">
        <BackButton onClick={onBack} />
        {error ? (
          <p role="alert" className="mt-6 text-alfa-red-dark">{error}</p>
        ) : (
          <div className="mt-6 h-96 rounded-3xl bg-surface animate-pulse" />
        )}
      </main>
    );
  }

  const product = products[app.product_id];

  return (
    <main className="mx-auto max-w-6xl px-4 py-10">
      <BackButton onClick={onBack} />
      <div className="mt-4 flex flex-wrap items-center gap-3">
        <h1 className="text-3xl font-bold">{app.client?.name || 'Клиент'}</h1>
        <StatusBadge status={app.status} bank />
      </div>
      <p className="mt-1 text-alfa-gray-500">
        Заявка {app.id} · ИНН {app.client?.inn || app.inn} · {app.client?.type === 'IP' ? 'ИП' : 'ООО'} · создана{' '}
        {formatDateTime(app.created_at)}
      </p>

      <div className="mt-8 grid gap-6 lg:grid-cols-[1fr_400px] items-start">
        <div className="space-y-6 min-w-0">
          <Card title="Запрос клиента">
            <dl className="grid grid-cols-2 gap-4 sm:grid-cols-4">
              <Big label="Продукт" value={product?.name || app.product_id} small />
              <Big label="Сумма" value={formatRub(app.amount)} />
              <Big label="Срок" value={formatMonths(app.term_months)} />
              <Big label="Цель" value={app.purpose} small />
            </dl>
          </Card>

          <Card title="Скоринг">
            {app.scoring ? (
              <>
                <div className="flex flex-wrap items-center gap-6">
                  <div className="flex items-center gap-3">
                    <GradeBadge grade={app.scoring.grade} />
                    <span className="text-alfa-gray-500">грейд</span>
                  </div>
                  <Big label="Балл" value={app.scoring.score} />
                  <Big label="Вероятность дефолта (PD)" value={`${(Number(app.scoring.pd) * 100).toLocaleString('ru-RU', { maximumFractionDigits: 1 })} %`} />
                  {app.scoring.model_version && <Big label="Модель" value={app.scoring.model_version} small />}
                </div>
                {app.scoring.reasons?.length > 0 && (
                  <>
                    <h3 className="mt-5 text-sm font-semibold text-alfa-gray-500">Факторы оценки</h3>
                    <ul className="mt-2 space-y-1">
                      {app.scoring.reasons.map((r) => (
                        <li key={r} className="flex gap-2">
                          <span className="mt-2 h-1.5 w-1.5 shrink-0 rounded-full bg-alfa-black" />
                          {r}
                        </li>
                      ))}
                    </ul>
                  </>
                )}
              </>
            ) : (
              <p className="text-alfa-gray-500">
                {app.history?.some((h) => h.status === 'stop_factor')
                  ? 'Скоринг не проводился: сработал стоп-фактор.'
                  : 'Скоринг ещё не рассчитан.'}
              </p>
            )}
          </Card>

          <Card title="Данные из внешних источников">
            {app.enrichment ? (
              <div className="grid gap-4 md:grid-cols-3">
                {SOURCES.map((source) => (
                  <Source key={source.key} source={source} data={app.enrichment[source.key]} />
                ))}
              </div>
            ) : (
              <p className="text-alfa-gray-500">Данные ещё не получены.</p>
            )}
          </Card>

          {app.info_answers && (
            <Card title="Ответ клиента на дозапрос">
              <dl className="space-y-2">
                {Object.entries(app.info_answers).map(([key, value]) => (
                  <div key={key} className="flex justify-between gap-4">
                    <dt className="text-alfa-gray-500">{INFO_FIELDS.find((f) => f.key === key)?.label || key}</dt>
                    <dd className="font-semibold text-right">
                      {key === 'monthly_revenue' ? formatRub(value) : String(value || '—')}
                    </dd>
                  </div>
                ))}
              </dl>
            </Card>
          )}

          <Card title="История">
            <ul className="space-y-2 text-sm">
              {(app.history || []).map((h, i) => (
                <li key={i} className="flex gap-3">
                  <span className="shrink-0 w-20 text-alfa-gray-500 tabular-nums">{formatTime(h.at)}</span>
                  <span>{h.comment || STAGES[h.status] || statusLabel(h.status)}</span>
                </li>
              ))}
            </ul>
          </Card>
        </div>

        <aside className="min-w-0 lg:sticky lg:top-6">
          {app.status === 'manual_review' ? (
            <DecisionForm app={app} product={product} onDecided={setApp} />
          ) : (
            <DecisionSummary app={app} />
          )}
        </aside>
      </div>
    </main>
  );
}

// --- Панель решения ---

function DecisionForm({ app, product, onDecided }) {
  const requested = Number(app.amount);
  const [outcome, setOutcome] = useState('approved');
  const [amount, setAmount] = useState(requested);
  const [term, setTerm] = useState(app.term_months);
  const [rate, setRate] = useState(defaultRate(product, app.scoring?.grade));
  const [infoKeys, setInfoKeys] = useState([INFO_FIELDS[0].key]);
  const [infoMessage, setInfoMessage] = useState('Уточните, пожалуйста, данные о выручке');
  const [reasons, setReasons] = useState(REASON_TEMPLATES.approved);
  const [comment, setComment] = useState('');
  const [errors, setErrors] = useState({});
  const [formError, setFormError] = useState('');
  const [loading, setLoading] = useState(false);

  function pickOutcome(key) {
    setOutcome(key);
    setReasons(REASON_TEMPLATES[key]);
    setErrors({});
    if (key === 'counter_offer') {
      // Подсказка для встречного: 60 % суммы, срок на полгода больше.
      setAmount(Math.max(Number(product?.min_amount || 0), Math.floor((requested * 0.6) / 50000) * 50000));
      setTerm(Math.min(product?.max_term_months || 60, app.term_months + 6));
      setRate(clampRate(product, defaultRate(product, app.scoring?.grade) + 1));
    } else if (key === 'approved') {
      setAmount(requested);
      setTerm(app.term_months);
      setRate(defaultRate(product, app.scoring?.grade));
    }
  }

  const withTerms = outcome === 'approved' || outcome === 'counter_offer';
  const payment = withTerms ? monthlyPayment(amount, rate, term) : null;

  async function handleSubmit(event) {
    event.preventDefault();
    setFormError('');
    const body = {
      outcome,
      reasons: reasons.split('\n').map((r) => r.trim()).filter(Boolean),
      comment: comment.trim() || null,
    };
    if (!body.comment) {
      setErrors({ comment: 'Напишите комментарий: он сохраняется в истории проверок' });
      return;
    }
    if (withTerms) {
      body.approved_amount = Number(amount).toFixed(2);
      body.term_months = Number(term);
      body.rate = Number(rate);
    }
    if (outcome === 'info_requested') {
      body.info_request = {
        message: infoMessage.trim(),
        fields: INFO_FIELDS.filter((f) => infoKeys.includes(f.key)).map((f) => ({ ...f, required: f.type !== 'file' })),
      };
    }
    setLoading(true);
    try {
      onDecided(await bankDecide(app.id, body));
    } catch (e) {
      setErrors(fieldErrors(e));
      setFormError(e.message);
    } finally {
      setLoading(false);
    }
  }

  return (
    <form onSubmit={handleSubmit} noValidate className="rounded-3xl bg-surface p-6">
      <h2 className="text-lg font-bold">Решение по заявке</h2>
      <p className="mt-1 text-sm text-alfa-gray-500">Клиент сразу увидит решение и причины в своём кабинете.</p>

      <div className="mt-5 grid grid-cols-2 gap-2">
        {OUTCOMES.map((o) => (
          <button
            key={o.key}
            type="button"
            onClick={() => pickOutcome(o.key)}
            aria-pressed={outcome === o.key}
            className={`h-11 rounded-xl font-medium transition ${
              outcome === o.key
                ? o.key === 'rejected'
                  ? 'bg-alfa-red text-white'
                  : 'bg-alfa-black text-white'
                : 'bg-alfa-gray-100 hover:bg-alfa-gray-50'
            }`}
          >
            {o.label}
          </button>
        ))}
      </div>

      {withTerms && (
        <div className="mt-5 space-y-3">
          <NumberField label="Сумма, ₽" value={amount} onChange={setAmount} error={errors.approved_amount} grouped />
          <div className="grid grid-cols-2 gap-3">
            <NumberField label="Срок, мес." value={term} onChange={setTerm} error={errors.term_months} />
            <NumberField label="Ставка, %" value={rate} onChange={setRate} error={errors.rate} decimal />
          </div>
          <p className="rounded-xl bg-alfa-gray-50 px-4 py-3 text-sm">
            Платёж в месяц: <span className="font-semibold">{formatRub(payment)}</span>
            {outcome === 'counter_offer' && (
              <span className="block text-alfa-gray-500">
                Клиент просил {formatRub(requested)} на {formatMonths(app.term_months)}
              </span>
            )}
          </p>
        </div>
      )}

      {outcome === 'info_requested' && (
        <div className="mt-5 space-y-3">
          <p className="text-sm font-semibold">Что запросить у клиента</p>
          {INFO_FIELDS.map((f) => (
            <label key={f.key} className="flex gap-3 items-start cursor-pointer">
              <input
                type="checkbox"
                checked={infoKeys.includes(f.key)}
                onChange={(e) =>
                  setInfoKeys((keys) => (e.target.checked ? [...keys, f.key] : keys.filter((k) => k !== f.key)))
                }
                className="mt-1 h-4 w-4 accent-alfa-red"
              />
              <span className="text-sm">{f.label}</span>
            </label>
          ))}
          {errors.info_request && <p className="text-sm text-alfa-red-dark">{errors.info_request}</p>}
          <TextArea label="Сообщение клиенту" value={infoMessage} onChange={setInfoMessage} rows={2} />
        </div>
      )}

      <div className="mt-5">
        <TextArea
          label="Причины для клиента (каждая с новой строки)"
          value={reasons}
          onChange={setReasons}
          rows={3}
          error={errors.reasons}
        />
        <p className="mt-1 text-xs text-alfa-gray-500">Пишите простым языком, без банковских терминов.</p>
      </div>
      <div className="mt-4">
        <TextArea label="Внутренний комментарий, обязательно (клиент не видит)" value={comment} onChange={setComment} rows={2} error={errors.comment} />
      </div>

      {formError && (
        <p role="alert" className="mt-4 rounded-xl bg-alfa-red/10 px-4 py-3 text-sm text-alfa-red-dark">
          {formError}
        </p>
      )}

      <button
        type="submit"
        disabled={loading}
        className="mt-5 w-full h-14 rounded-2xl bg-alfa-red text-white font-semibold text-lg transition hover:bg-alfa-red-dark disabled:opacity-60 disabled:cursor-wait"
      >
        {loading ? 'Отправляем…' : 'Отправить решение'}
      </button>
    </form>
  );
}

function DecisionSummary({ app }) {
  const d = app.decision;
  const byOfficer = d?.source === 'bank' || app.history?.some((h) => h.comment === 'Решение принял кредитный специалист');
  return (
    <section className="rounded-3xl bg-surface p-6">
      <h2 className="text-lg font-bold">Решение</h2>
      {!d ? (
        <p className="mt-2 text-alfa-gray-500">
          Заявка в автоматической обработке. Если скоринг окажется пограничным, она придёт к вам на ручной разбор.
        </p>
      ) : (
        <>
          <p className="mt-1 text-sm text-alfa-gray-500">
            {byOfficer ? 'Принял кредитный специалист' : 'Принято автоматически по правилам'}
          </p>
          <div className="mt-4">
            <StatusBadge status={d.outcome} bank />
          </div>
          {d.approved_amount && (
            <dl className="mt-4 grid grid-cols-2 gap-3">
              <Big label="Сумма" value={formatRub(d.approved_amount)} />
              <Big label="Срок" value={formatMonths(d.term_months)} />
              <Big label="Ставка" value={formatRate(d.rate)} />
              <Big label="Платёж" value={formatRub(d.monthly_payment)} />
            </dl>
          )}
          {d.reasons?.length > 0 && (
            <>
              <h3 className="mt-4 text-sm font-semibold text-alfa-gray-500">Причины для клиента</h3>
              <ul className="mt-1 space-y-1 text-sm">
                {d.reasons.map((r) => (
                  <li key={r}>• {r}</li>
                ))}
              </ul>
            </>
          )}
          {app.bank_comment && (
            <p className="mt-4 rounded-xl bg-alfa-gray-50 px-4 py-3 text-sm">
              <span className="font-semibold">Комментарий: </span>
              {app.bank_comment}
            </p>
          )}
          <p className="mt-4 text-sm text-alfa-gray-500">Сейчас у клиента: {statusLabel(app.status).toLowerCase()}</p>
        </>
      )}
    </section>
  );
}

// --- Мелкие компоненты ---

function BackButton({ onClick }) {
  return (
    <button onClick={onClick} className="text-alfa-gray-500 hover:text-ink">
      ← Очередь заявок
    </button>
  );
}

function Card({ title, children }) {
  return (
    <section className="rounded-3xl bg-surface p-6">
      <h2 className="mb-4 text-lg font-bold">{title}</h2>
      {children}
    </section>
  );
}

function Big({ label, value, small = false }) {
  return (
    <div className="min-w-0">
      <dt className="text-sm text-alfa-gray-500">{label}</dt>
      <dd className={`mt-1 font-bold ${small ? 'text-base' : 'text-xl'}`}>{value ?? '—'}</dd>
    </div>
  );
}

function Source({ source, data }) {
  if (!data) return null;
  return (
    <div className="rounded-2xl bg-alfa-gray-50 p-4 min-w-0">
      <h3 className="font-semibold">{source.title}</h3>
      <dl className="mt-3 space-y-2 text-sm">
        {Object.entries(data).map(([key, value]) => {
          const [label, format = (v) => String(v), isRisk = () => false] = source.fields[key] || [key];
          const risk = isRisk(value);
          return (
            <div key={key}>
              <dt className="text-alfa-gray-500">{label}</dt>
              <dd className={`font-medium ${risk ? 'text-alfa-red-dark' : ''}`}>
                {risk && '⚠ '}
                {format(value)}
              </dd>
            </div>
          );
        })}
      </dl>
    </div>
  );
}

function NumberField({ label, value, onChange, error, grouped = false, decimal = false }) {
  return (
    <label className="block">
      <span className="text-sm text-alfa-gray-500">{label}</span>
      <input
        inputMode={decimal ? 'decimal' : 'numeric'}
        value={grouped ? Number(value || 0).toLocaleString('ru-RU') : String(value ?? '').replace('.', decimal ? ',' : '.')}
        onChange={(e) => {
          const raw = decimal ? e.target.value.replace(',', '.').replace(/[^\d.]/g, '') : e.target.value.replace(/\D/g, '');
          onChange(decimal ? raw : Number(raw || 0));
        }}
        className={`mt-1 w-full min-w-0 rounded-xl bg-alfa-gray-100 px-4 h-12 font-semibold outline-none border-2 transition focus:bg-surface ${
          error ? 'border-alfa-red' : 'border-transparent focus:border-ink/60'
        }`}
      />
      {error && <p className="mt-1 text-sm text-alfa-red-dark">{error}</p>}
    </label>
  );
}

function TextArea({ label, value, onChange, rows = 3, error }) {
  return (
    <label className="block">
      <span className="text-sm text-alfa-gray-500">{label}</span>
      <textarea
        value={value}
        onChange={(e) => onChange(e.target.value)}
        rows={rows}
        className={`mt-1 w-full min-w-0 rounded-xl bg-alfa-gray-100 px-4 py-3 outline-none border-2 transition focus:bg-surface resize-y ${
          error ? 'border-alfa-red' : 'border-transparent focus:border-ink/60'
        }`}
      />
      {error && <p className="mt-1 text-sm text-alfa-red-dark">{error}</p>}
    </label>
  );
}

// --- Вспомогательное ---

// Ставка по умолчанию. Настоящий бэк считает «одобрение» только на исходных условиях, то есть по базовой
// ставке продукта (середина диапазона); любые изменения оформляются встречным предложением.
function defaultRate(product, grade) {
  if (!USE_MOCKS && product?.rate_to != null) return (Number(product.rate_from) + Number(product.rate_to)) / 2;
  const base = Number(product?.rate_from ?? 18);
  const extra = { A: 0.5, B: 1, C: 2, D: 3, E: 4, F: 5, G: 6 }[grade] ?? 2;
  return Math.round((base + extra) * 10) / 10;
}

// Ставка не выходит за диапазон продукта, иначе бэк отклонит решение.
function clampRate(product, rate) {
  const lo = Number(product?.rate_from ?? rate);
  const hi = Number(product?.rate_to ?? rate);
  return Math.min(hi, Math.max(lo, rate));
}

function monthsSince(dateStr) {
  const d = new Date(dateStr);
  const now = new Date();
  return (now.getFullYear() - d.getFullYear()) * 12 + (now.getMonth() - d.getMonth());
}
