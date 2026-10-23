import { useEffect, useState } from 'react';
import { bankGetApplication, bankDecide, fieldErrors } from '../../api/client';
import { STAGES, statusLabel } from '../../api/statuses';
import StatusBadge, { GradeBadge } from '../../components/StatusBadge';
import { formatDateTime, formatMonths, formatRate, formatRub, formatTime, monthlyPayment } from '../../utils/format';

const POLL_MS = 3000;

// Подписи и проверки для полей обогащения (docs/bank-api.md, раздел «Карточка»).
// [подпись, формат, риск?]. Незнакомые поля показываются как есть.
const SOURCES = [
  {
    key: 'egrul',
    title: 'ЕГРЮЛ / ЕГРИП',
    fields: {
      status: ['Статус', (v) => v, (v) => v !== 'Действует'],
      registered_at: ['Дата регистрации', (v) => new Date(v).toLocaleDateString('ru-RU'), (v) => monthsSince(v) < 12],
      okved: ['Основной ОКВЭД'],
      region: ['Регион'],
      liquidation: ['Ликвидация', (v) => (v ? 'Да' : 'Нет'), (v) => v === true],
    },
  },
  {
    key: 'fns',
    title: 'ФНС',
    fields: {
      revenue_last_year: ['Выручка за прошлый год', formatRub],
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
      requests_30d: ['Запросов за 30 дней', (v) => v, (v) => Number(v) >= 3],
    },
  },
];

// Признаки скоркарты (scoring.points) человеческими словами.
const FEATURES = {
  account_margin: 'Чистый приток по счёту',
  turnover_cv: 'Стабильность оборотов',
  tax_debt_amount: 'Налоговая задолженность',
  dpd30_count: 'Просрочки 30+ дней',
  business_age_years: 'Возраст бизнеса',
  pti: 'Платёжная нагрузка (PTI)',
  arbitration_cases: 'Арбитражные дела',
  log_revenue_12m: 'Оборот за 12 месяцев',
  equity_ratio: 'Доля собственного капитала',
  inquiries_30d: 'Запросы КИ за 30 дней',
};

// Что сотрудник может запросить у клиента. Бэк v0.4 принимает только эти три ключа.
const INFO_FIELDS = [
  { key: 'has_bank_statement', label: 'Выписка по расчётному счёту за 12 месяцев', type: 'boolean' },
  { key: 'has_financial_statements', label: 'Бухгалтерская отчётность', type: 'boolean' },
  { key: 'declared_revenue', label: 'Уточнённая годовая выручка, ₽', type: 'number' },
];

const OUTCOMES = [
  { key: 'approved', label: 'Одобрить' },
  { key: 'counter_offer', label: 'Встречное' },
  { key: 'info_requested', label: 'Дозапрос' },
  { key: 'rejected', label: 'Отказать' },
];

// Шаблоны причин для клиента: сотрудник правит их под конкретную заявку.
const REASON_TEMPLATES = {
  approved: 'Сведения о компании проверены кредитным специалистом',
  counter_offer: 'После проверки можем предложить меньшую сумму, чтобы платёж был посильным для бизнеса',
  info_requested: 'Чтобы принять решение, нам нужно подтвердить сведения о компании',
  rejected: 'После проверки финансовые показатели пока не позволяют выдать кредит',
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
        Заявка № {String(app.id).slice(0, 8).toUpperCase()} · ИНН {app.client?.inn || app.inn} ·{' '}
        {app.client?.type === 'IP' ? 'ИП' : 'ООО'} · создана {formatDateTime(app.created_at)}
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
            {app.scoring ? <Scoring scoring={app.scoring} /> : <p className="text-alfa-gray-500">Скоринг ещё не рассчитан.</p>}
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
            <p className="mt-3 text-xs text-alfa-gray-500">
              Данные взяты из снимка заявки, полученного при проверке. Синтетические данные демо, внешние реестры не вызываются.
            </p>
          </Card>

          <Card title="Запросы к источникам">
            <SourceLog sources={app.sources} consents={app.consents} />
          </Card>

          <Card title="Журнал конвейера">
            <PipelineLog steps={app.steps} />
          </Card>

          {app.reviews?.length > 0 && (
            <Card title="Журнал решений сотрудников">
              <ul className="space-y-3">
                {app.reviews.map((r) => (
                  <li key={r.evaluation_id} className="rounded-2xl bg-alfa-gray-50 p-4">
                    <div className="flex flex-wrap items-center gap-2 text-sm">
                      <StatusBadge status={r.outcome} bank />
                      <span className="text-alfa-gray-500">
                        {r.employee_id} · {formatDateTime(r.created_at)}
                      </span>
                    </div>
                    <p className="mt-2">{r.comment}</p>
                  </li>
                ))}
              </ul>
              <p className="mt-3 text-xs text-alfa-gray-500">Клиент этот журнал не видит.</p>
            </Card>
          )}

          <Card title="История">
            <ul className="space-y-2 text-sm">
              {(app.events || []).map((e, i) => (
                <li key={i} className="flex gap-3">
                  <span className="shrink-0 w-20 text-alfa-gray-500 tabular-nums">{formatTime(e.created_at)}</span>
                  <span>{STAGES[e.status] || statusLabel(e.status)}</span>
                </li>
              ))}
            </ul>
          </Card>
        </div>

        <aside className="min-w-0 lg:sticky lg:top-6">
          {app.status === 'manual_review' ? (
            <DecisionForm key={app.id} app={app} product={product} onDecided={setApp} />
          ) : (
            <DecisionSummary app={app} />
          )}
        </aside>
      </div>
    </main>
  );
}

// --- Скоринг ---

function Scoring({ scoring }) {
  const points = Object.entries(scoring.points || {});
  return (
    <>
      <div className="flex flex-wrap items-center gap-6">
        <div className="flex items-center gap-3">
          <GradeBadge grade={scoring.grade} />
          <span className="text-alfa-gray-500">{scoring.grade_name || 'грейд'}</span>
        </div>
        <Big label="Балл" value={scoring.score} />
        <Big
          label="Вероятность дефолта (PD)"
          value={`${(Number(scoring.pd) * 100).toLocaleString('ru-RU', { maximumFractionDigits: 2 })} %`}
        />
        {scoring.model_version && <Big label="Модель" value={scoring.model_version} small />}
      </div>

      {scoring.reasons?.length > 0 && (
        <>
          <h3 className="mt-5 text-sm font-semibold text-alfa-gray-500">Что снизило оценку</h3>
          <ul className="mt-2 space-y-2">
            {scoring.reasons.map((r, i) => (
              <li key={i} className="flex gap-2">
                <span className="mt-2 h-1.5 w-1.5 shrink-0 rounded-full bg-alfa-black" />
                <span>
                  {typeof r === 'string' ? r : r.text}
                  {r.detail && <span className="block text-sm text-alfa-gray-500">{r.detail}</span>}
                </span>
              </li>
            ))}
          </ul>
        </>
      )}

      {points.length > 0 && (
        <details className="mt-5">
          <summary className="cursor-pointer text-sm font-medium text-alfa-gray-500 hover:text-ink">
            Баллы по факторам скоркарты
          </summary>
          <table className="mt-3 w-full text-sm">
            <thead className="text-alfa-gray-500">
              <tr>
                <th className="py-1 text-left font-medium">Фактор</th>
                <th className="py-1 text-left font-medium">Значение</th>
                <th className="py-1 text-right font-medium">Баллы</th>
              </tr>
            </thead>
            <tbody>
              {points.map(([key, p]) => {
                const low = p.points < p.avg_points;
                return (
                  <tr key={key} className="border-t border-alfa-gray-100">
                    <td className="py-2 pr-3">{FEATURES[key] || key}</td>
                    <td className="py-2 pr-3 text-alfa-gray-500">{p.bin}</td>
                    <td className={`py-2 text-right tabular-nums whitespace-nowrap ${low ? 'text-alfa-red-dark' : ''}`}>
                      {p.points} из {p.max_points}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
          <p className="mt-2 text-xs text-alfa-gray-500">Красным отмечены факторы ниже среднего по выборке.</p>
        </details>
      )}
    </>
  );
}

// --- Панель решения ---

// Правила бэка (docs/bank-api.md, «Решение»): одобрение только на запрошенных условиях по базовой ставке
// продукта; встречное меняет хотя бы одно условие, сумма не больше запрошенной, ставка в диапазоне продукта.
function DecisionForm({ app, product, onDecided }) {
  const requested = Number(app.amount);
  const baseRate = product?.base_rate ?? null;
  const [outcome, setOutcome] = useState('approved');
  const [amount, setAmount] = useState(requested);
  const [term, setTerm] = useState(app.term_months);
  const [rate, setRate] = useState(baseRate);
  const [infoKeys, setInfoKeys] = useState([INFO_FIELDS[0].key]);
  const [infoMessage, setInfoMessage] = useState('Подтвердите, пожалуйста, сведения о компании');
  const [reasons, setReasons] = useState(REASON_TEMPLATES.approved);
  const [comment, setComment] = useState('');
  const [errors, setErrors] = useState({});
  const [formError, setFormError] = useState('');
  const [loading, setLoading] = useState(false);

  function pickOutcome(key) {
    setOutcome(key);
    setReasons(REASON_TEMPLATES[key]);
    setErrors({});
    setFormError('');
    if (key === 'counter_offer') {
      // Подсказка для встречного: 60 % запрошенной суммы на тех же условиях.
      const min = Number(product?.min_amount || 0);
      setAmount(Math.max(min, Math.floor((requested * 0.6) / 50000) * 50000));
      setTerm(app.term_months);
      setRate(baseRate);
    } else {
      setAmount(requested);
      setTerm(app.term_months);
      setRate(baseRate);
    }
  }

  const withTerms = outcome === 'approved' || outcome === 'counter_offer';
  const payment = withTerms ? monthlyPayment(amount, Number(rate), term) : null;

  function validate() {
    const e = {};
    if (!reasons.trim()) e.reasons = 'Напишите хотя бы одну причину для клиента';
    if (!comment.trim()) e.comment = 'Напишите комментарий: он сохраняется в журнале решений';
    if (outcome === 'counter_offer' && product) {
      if (amount > requested) e.approved_amount = 'Не больше запрошенной суммы';
      else if (amount < Number(product.min_amount)) e.approved_amount = `Не меньше ${formatRub(product.min_amount)}`;
      if (term < product.min_term_months || term > product.max_term_months) {
        e.term_months = `От ${product.min_term_months} до ${product.max_term_months}`;
      }
      if (Number(rate) < product.rate_from || Number(rate) > product.rate_to) {
        e.rate = `От ${formatRate(product.rate_from)} до ${formatRate(product.rate_to)}`;
      }
      if (amount === requested && term === app.term_months && Number(rate) === baseRate) {
        e.approved_amount = 'Измените хотя бы одно условие или выберите «Одобрить»';
      }
    }
    if (outcome === 'info_requested') {
      if (!infoKeys.length) e.info_request = 'Выберите, что запросить';
      if (!infoMessage.trim()) e.info_message = 'Напишите сообщение клиенту';
    }
    return e;
  }

  async function handleSubmit(event) {
    event.preventDefault();
    setFormError('');
    const localErrors = validate();
    setErrors(localErrors);
    if (Object.keys(localErrors).length) return;

    const body = {
      outcome,
      reasons: reasons.split('\n').map((r) => r.trim()).filter(Boolean),
      comment: comment.trim(),
    };
    if (withTerms) {
      body.approved_amount = Number(amount).toFixed(2);
      body.term_months = Number(term);
      body.rate = Number(rate);
    }
    if (outcome === 'info_requested') {
      body.info_request = {
        message: infoMessage.trim(),
        fields: INFO_FIELDS.filter((f) => infoKeys.includes(f.key)).map((f) => ({ ...f, required: true })),
      };
    }
    setLoading(true);
    try {
      onDecided(await bankDecide(app.id, body));
    } catch (e) {
      setErrors(fieldErrors(e));
      setFormError(e.status === 409 ? 'По заявке уже приняли решение. Обновите карточку.' : e.message);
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

      {outcome === 'approved' && (
        <div className="mt-5 rounded-xl bg-alfa-gray-50 px-4 py-3">
          <dl className="grid grid-cols-2 gap-3">
            <Big label="Сумма" value={formatRub(requested)} small />
            <Big label="Срок" value={formatMonths(app.term_months)} small />
            <Big label="Ставка" value={formatRate(baseRate)} small />
            <Big label="Платёж" value={formatRub(payment)} small />
          </dl>
          <p className="mt-3 text-xs text-alfa-gray-500">
            Одобрение выдаётся на условиях клиента по базовой ставке продукта. Чтобы изменить условия, выберите
            «Встречное».
          </p>
        </div>
      )}

      {outcome === 'counter_offer' && (
        <div className="mt-5 space-y-3">
          <NumberField label="Сумма, ₽" value={amount} onChange={setAmount} error={errors.approved_amount} grouped />
          <div className="grid grid-cols-2 gap-3">
            <NumberField label="Срок, мес." value={term} onChange={setTerm} error={errors.term_months} />
            <NumberField label="Ставка, %" value={rate} onChange={setRate} error={errors.rate} decimal />
          </div>
          <p className="rounded-xl bg-alfa-gray-50 px-4 py-3 text-sm">
            Платёж в месяц: <span className="font-semibold">{formatRub(payment)}</span>
            <span className="block text-alfa-gray-500">
              Клиент просил {formatRub(requested)} на {formatMonths(app.term_months)}
              {product && `. Ставка продукта ${formatRate(product.rate_from)}–${formatRate(product.rate_to)}`}
            </span>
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
          <TextArea
            label="Сообщение клиенту"
            value={infoMessage}
            onChange={setInfoMessage}
            rows={2}
            error={errors.info_message}
          />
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
        <TextArea
          label="Внутренний комментарий, обязательно (клиент не видит)"
          value={comment}
          onChange={setComment}
          rows={2}
          error={errors.comment}
        />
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
  return (
    <section className="rounded-3xl bg-surface p-6">
      <h2 className="text-lg font-bold">Решение</h2>
      {!d ? (
        <p className="mt-2 text-alfa-gray-500">
          {app.status === 'draft'
            ? 'Клиент ещё не отправил заявку.'
            : 'Решения пока нет. Если оценка окажется пограничной, заявка придёт к вам на ручной разбор.'}
        </p>
      ) : (
        <>
          <p className="mt-1 text-sm text-alfa-gray-500">
            {d.source === 'bank' ? 'Принял кредитный специалист' : 'Принято автоматически по правилам'}
            {d.policy_version && ` · ${d.manual_policy_version || d.policy_version}`}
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
                {d.reasons.map((r, i) => (
                  <li key={i}>• {r}</li>
                ))}
              </ul>
            </>
          )}
          {d.info_request && (
            <>
              <h3 className="mt-4 text-sm font-semibold text-alfa-gray-500">Запрошено у клиента</h3>
              <ul className="mt-1 space-y-1 text-sm">
                {d.info_request.fields.map((f) => (
                  <li key={f.key}>• {f.label}</li>
                ))}
              </ul>
            </>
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

const ATTEMPT_STATUS = {
  ok: 'ответ получен',
  timeout: 'нет ответа за время ожидания',
  unavailable: 'сервис недоступен',
  not_found: 'данных нет',
  error: 'ответ не соответствует контракту',
};

// Все попытки запросов к источникам и сырой ответ каждого: по ним видно, на чём основано решение.
function SourceLog({ sources = [], consents = [] }) {
  if (!sources.length) return <p className="text-alfa-gray-500">Запросов к источникам пока не было.</p>;
  return (
    <div className="space-y-3">
      <ul className="space-y-3">
        {sources.map((source) => (
          <li key={source.source} className="rounded-2xl bg-alfa-gray-50 p-4 min-w-0">
            <div className="flex flex-wrap items-center gap-2">
              <h3 className="font-semibold">{source.label}</h3>
              <span className="rounded-full bg-alfa-gray-100 px-2 py-0.5 text-xs">
                {source.internal ? 'система банка' : 'внешний источник'}
              </span>
            </div>
            <ul className="mt-2 space-y-1 text-sm">
              {source.attempts.map((a) => (
                <li key={a.attempt} className={a.status === 'ok' ? '' : 'text-alfa-red-dark'}>
                  Попытка {a.attempt}: {ATTEMPT_STATUS[a.status] ?? a.status}, {a.duration_ms} мс
                  <span className="text-alfa-gray-500"> · {formatTime(a.requested_at)}</span>
                  {a.error && <span className="block text-xs text-alfa-gray-500">{a.error}</span>}
                </li>
              ))}
            </ul>
            {source.response && (
              <details className="mt-2">
                <summary className="cursor-pointer text-sm text-alfa-gray-500 hover:text-ink">Ответ источника</summary>
                <pre className="mt-2 max-h-72 overflow-auto rounded-xl bg-surface p-3 text-xs">{JSON.stringify(source.response, null, 2)}</pre>
              </details>
            )}
          </li>
        ))}
      </ul>
      {consents.map((c) => (
        <p key={c.given_at} className="text-sm text-alfa-gray-500">
          Согласие клиента на запрос кредитной истории: дано {formatDateTime(c.given_at)}, версия текста {c.text_version}.
        </p>
      ))}
    </div>
  );
}

// Этапы последнего прогона конвейера с подробностями, которые клиент не видит.
function PipelineLog({ steps = [] }) {
  if (!steps.length) return <p className="text-alfa-gray-500">Конвейер ещё не запускался.</p>;
  return (
    <ol className="space-y-3">
      {steps.map((step, i) => (
        <li key={i} className="rounded-2xl bg-alfa-gray-50 p-4 min-w-0">
          <div className="flex flex-wrap items-baseline justify-between gap-2">
            <h3 className="font-semibold">
              {step.status === 'failed' ? '⚠ ' : ''}
              {STEP_TITLES[step.step] ?? step.step}
            </h3>
            <span className="text-sm text-alfa-gray-500 tabular-nums">
              {formatTime(step.started_at)} – {formatTime(step.finished_at)}
            </span>
          </div>
          <p className={`mt-1 text-sm ${step.status === 'failed' ? 'text-alfa-red-dark' : ''}`}>{step.text}</p>
          {step.details && Object.keys(step.details).length > 0 && (
            <details className="mt-2">
              <summary className="cursor-pointer text-sm text-alfa-gray-500 hover:text-ink">Подробности</summary>
              <pre className="mt-2 max-h-72 overflow-auto rounded-xl bg-surface p-3 text-xs">{JSON.stringify(step.details, null, 2)}</pre>
            </details>
          )}
        </li>
      ))}
    </ol>
  );
}

const STEP_TITLES = {
  checking: 'Проверка заявки',
  enrichment: 'Данные из источников',
  scoring: 'Скоринг',
  decision: 'Кредитное решение',
  interrupted: 'Обработка прервана',
  internal: 'Внутренняя ошибка',
};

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

function monthsSince(dateStr) {
  const d = new Date(dateStr);
  const now = new Date();
  return (now.getFullYear() - d.getFullYear()) * 12 + (now.getMonth() - d.getMonth());
}
