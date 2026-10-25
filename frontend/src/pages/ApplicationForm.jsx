import { useState } from 'react';
import WhatIfCalculator from '../components/WhatIfCalculator';
import { createApplication, listApplications, submitApplication, updateApplication, fieldErrors, sameProduct } from '../api/client';

// Если в каталоге нет лимитов продукта, берём общие.
const DEFAULT_LIMITS = { minAmount: 100000, maxAmount: 30000000, minTerm: 3, maxTerm: 60 };
// Шаблоны цели, если у продукта нет своего списка.
const DEFAULT_PURPOSES = ['Закупка товара', 'Пополнение оборотных средств', 'Зарплата сотрудникам', 'Покупка оборудования'];
const PURPOSE_MAX = 500;

// Форма заявки. Создаёт черновик, сразу отправляет его и вызывает onSubmitted(application).
// Компания клиента и текст согласия приходят в me (GET /me): ИНН вводить не нужно.
// draft: уже созданный черновик (продолжение с экрана заявки): условия берутся из него, при отправке правятся PATCH.
// initial: { amount, term, purpose } из адреса, например перенос условий прежней заявки.
export default function ApplicationForm({ product, draft: existing = null, initial = {}, offer = null, me, onBack, onSubmitted }) {
  const limits = {
    minAmount: Number(product.min_amount ?? DEFAULT_LIMITS.minAmount),
    maxAmount: Number(product.max_amount ?? DEFAULT_LIMITS.maxAmount),
    minTerm: product.min_term_months ?? DEFAULT_LIMITS.minTerm,
    maxTerm: product.max_term_months ?? DEFAULT_LIMITS.maxTerm,
  };
  const purposes = product.purposes ?? [];

  const company = me?.company;
  const consent = me?.consents?.bki_request;
  // Типовая заявка клиента из профиля подставляется, если это тот же продукт.
  const last = me?.last_request && sameProduct(me.last_request.product_id, product.id) ? me.last_request : null;

  const [amount, setAmount] = useState(
    clamp(Number(existing?.amount ?? initial.amount ?? last?.amount ?? 1500000), limits.minAmount, limits.maxAmount),
  );
  const [term, setTerm] = useState(clamp(existing?.term_months ?? initial.term ?? last?.term_months ?? 12, limits.minTerm, limits.maxTerm));
  const [purpose, setPurpose] = useState(existing?.purpose ?? initial.purpose ?? last?.purpose ?? '');
  const [agree, setAgree] = useState(false);

  const [errors, setErrors] = useState({});
  const [formError, setFormError] = useState('');
  const [loading, setLoading] = useState(false);
  // Черновик, который уже есть на сервере: после ошибки отправки он используется повторно, а не создаётся второй.
  const [draft, setDraft] = useState(existing);
  // Запрос на создание мог дойти до сервера, а ответ потеряться: перед новым созданием ищем свой свежий черновик.
  const [createUncertain, setCreateUncertain] = useState(false);

  function validate() {
    const e = {};
    if (amount < limits.minAmount || amount > limits.maxAmount) {
      e.amount = `Сумма от ${formatRub(limits.minAmount)} до ${formatRub(limits.maxAmount)}`;
    }
    if (term < limits.minTerm || term > limits.maxTerm) e.term_months = `Срок от ${limits.minTerm} до ${limits.maxTerm} месяцев`;
    if (!purpose.trim()) e.purpose = 'Укажите, на что нужны деньги';
    else if (purpose.length > PURPOSE_MAX) e.purpose = `Не больше ${PURPOSE_MAX} символов`;
    if (!agree) e.agree = 'Нужно согласие на запрос кредитной истории';
    return e;
  }

  async function handleSubmit(event) {
    event.preventDefault();
    setFormError('');
    const localErrors = validate();
    setErrors(localErrors);
    if (Object.keys(localErrors).length) return;

    setLoading(true);
    try {
      const terms = { product_id: product.id, amount: amount.toFixed(2), term_months: term, purpose: purpose.trim() };
      let app = draft;
      if (!app && createUncertain) app = await findLostDraft(terms);
      if (!app) {
        try {
          app = await createApplication(terms);
        } catch (e) {
          if (e.status === 0) setCreateUncertain(true);
          throw e;
        }
        setCreateUncertain(false);
      } else if (changes(app, terms)) {
        app = await updateApplication(app.id, changes(app, terms));
      }
      setDraft(app);
      const submitted = await submitApplication(app.id, { consent: agree });
      onSubmitted?.(submitted);
    } catch (e) {
      if (e.status === 422) {
        setErrors({ ...fieldErrors(e), ...errorField(e.message) });
        setFormError(e.message);
      } else if (e.status === 503) {
        setFormError('Оценка временно недоступна. Ваш черновик сохранён, попробуйте отправить ещё раз через минуту.');
      } else {
        setFormError(e.message);
      }
    } finally {
      setLoading(false);
    }
  }

  // Ошибка у поля пропадает, как только его начинают исправлять. Правки черновика уходят на сервер при отправке.
  function change(setter, field) {
    return (value) => {
      setter(value);
      if (field) setErrors((e) => ({ ...e, [field]: undefined }));
    };
  }

  // Банк считает предложение по середине диапазона ставок продукта, по ней и примерный платёж.
  const rate = product.base_rate ?? product.rate_from;
  const payment = rate != null ? monthlyPayment(amount, rate, term) : null;
  const rateText =
    product.rate_from != null && product.rate_to != null
      ? `${formatRate(product.rate_from)}–${formatRate(product.rate_to)} %`
      : rate != null
        ? `от ${formatRate(rate)} %`
        : null;

  return (
    <main className="mx-auto max-w-6xl px-4 py-10">
      <button onClick={onBack} className="text-alfa-gray-500 hover:text-ink">
        ← Все продукты
      </button>
      <h1 className="mt-4 text-3xl font-bold">{product.name}</h1>
      <p className="mt-2 text-alfa-gray-500 text-lg">
        {existing ? 'Черновик сохранён: проверьте условия и отправьте заявку.' : 'Заполните заявку, это займёт пару минут.'}
      </p>

      <form onSubmit={handleSubmit} noValidate className="mt-8 grid gap-6 lg:grid-cols-[1fr_360px] items-start">
        <div className="space-y-6 min-w-0">
          <Card title="Условия кредита">
            <AmountField
              value={amount}
              onChange={change(setAmount, 'amount')}
              min={limits.minAmount}
              max={limits.maxAmount}
              error={errors.amount}
            />
            <TermField
              value={term}
              onChange={change(setTerm, 'term_months')}
              min={limits.minTerm}
              max={limits.maxTerm}
              error={errors.term_months}
            />
          </Card>

          <Card title="На что нужны деньги">
            <PurposeField
              value={purpose}
              onChange={change(setPurpose, 'purpose')}
              templates={purposes.length ? purposes : DEFAULT_PURPOSES}
              error={errors.purpose}
            />
          </Card>

          <Card title="Ваша компания">
            {company && (
              <div className="rounded-2xl bg-alfa-gray-50 p-4">
                <p className="font-semibold">{company.name}</p>
                <p className="mt-1 text-sm text-alfa-gray-500">
                  ИНН {company.inn} · {company.legal_form} · зарегистрирована {formatDate(company.registered_at)}
                </p>
                <p className="mt-1 text-sm text-alfa-gray-500">
                  {company.representative.role === 'owner' ? 'Предприниматель' : 'Руководитель'}: {company.representative.full_name}
                </p>
              </div>
            )}
            <p className="text-sm text-alfa-gray-500">
              Данные о компании взяты из вашего профиля в банке, вводить их не нужно. Остальное узнаем сами: ЕГРЮЛ/ЕГРИП,
              налоговую, суды и кредитную историю.
            </p>
          </Card>
        </div>

        {/* Итог справа, на узком экране под формой */}
        <aside className="min-w-0 lg:sticky lg:top-6 rounded-3xl bg-surface p-6">
          <h2 className="text-lg font-bold">Ваша заявка</h2>
          <dl className="mt-4 space-y-3">
            <Row label="Сумма" value={formatRub(amount)} />
            <Row label="Срок" value={formatMonths(term)} />
            {rateText && <Row label="Ставка" value={rateText} />}
          </dl>
          {payment != null && (
            <div className="mt-5 rounded-2xl bg-alfa-gray-50 p-4">
              <p className="text-sm text-alfa-gray-500">Примерный платёж в месяц</p>
              <p className="mt-1 text-3xl font-bold">{formatRub(payment)}</p>
              <p className="mt-1 text-xs text-alfa-gray-500">
                По ставке {formatRate(rate)} %. Точные условия банк покажет в решении
              </p>
            </div>
          )}

          <WhatIfCalculator amount={amount} term={term} rate={rate} product={product} offer={offer} onAmount={change(setAmount, 'amount')} />

          <label className="mt-5 flex gap-3 items-start cursor-pointer">
            <input
              type="checkbox"
              checked={agree}
              onChange={(e) => {
                setAgree(e.target.checked);
                setErrors((er) => ({ ...er, agree: undefined }));
              }}
              className="mt-1 h-5 w-5 accent-alfa-red"
            />
            <span className="text-sm">{consent?.text ?? 'Согласен на запрос кредитной истории компании в бюро кредитных историй'}</span>
          </label>
          <ErrorText>{errors.agree}</ErrorText>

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
            {loading ? 'Отправляем…' : draft && !existing ? 'Отправить ещё раз' : 'Отправить заявку'}
          </button>
        </aside>
      </form>
    </main>
  );
}

// Изменённые поля относительно сохранённого черновика (для PATCH) или null, если менять нечего.
function changes(saved, terms) {
  const diff = {};
  if (Number(saved.amount) !== Number(terms.amount)) diff.amount = terms.amount;
  if (saved.term_months !== terms.term_months) diff.term_months = terms.term_months;
  if (saved.purpose !== terms.purpose) diff.purpose = terms.purpose;
  return Object.keys(diff).length ? diff : null;
}

// После потерянного ответа на создание: свой черновик с теми же условиями, созданный только что.
async function findLostDraft(terms) {
  const recent = await listApplications({ limit: 20 });
  return (
    recent.find(
      (a) =>
        a.status === 'draft' &&
        sameProduct(a.product_id, terms.product_id) &&
        Number(a.amount) === Number(terms.amount) &&
        a.term_months === terms.term_months &&
        a.purpose === terms.purpose,
    ) ?? null
  );
}

function Card({ title, children }) {
  return (
    <section className="rounded-3xl bg-surface p-6 space-y-6">
      <h2 className="text-lg font-bold">{title}</h2>
      {children}
    </section>
  );
}

function AmountField({ value, onChange, min, max, error }) {
  const step = max - min > 5000000 ? 100000 : 50000;

  return (
    <div>
      <span className="text-sm text-alfa-gray-500">Сумма</span>
      <div
        className={`mt-1 flex items-center rounded-2xl bg-alfa-gray-100 px-4 h-14 border-2 transition focus-within:bg-surface ${
          error ? 'border-alfa-red' : 'border-transparent focus-within:border-ink/60'
        }`}
      >
        <input
          inputMode="numeric"
          value={value ? value.toLocaleString('ru-RU') : ''}
          onChange={(e) => onChange(Number(e.target.value.replace(/\D/g, '').slice(0, 10)))}
          className="flex-1 min-w-0 bg-transparent outline-none text-xl font-semibold"
        />
        <span className="text-xl font-semibold text-alfa-gray-500">₽</span>
      </div>
      <input
        type="range"
        min={min}
        max={max}
        step={step}
        value={clamp(value, min, max)}
        onChange={(e) => onChange(Number(e.target.value))}
        className="mt-3 w-full accent-alfa-red"
      />
      <div className="flex justify-between text-sm text-alfa-gray-500">
        <span>{formatRub(min)}</span>
        <span>{formatRub(max)}</span>
      </div>
      <ErrorText>{error}</ErrorText>
    </div>
  );
}

// Срок: поле для ввода месяцев и ползунок, как у суммы.
function TermField({ value, onChange, min, max, error }) {
  return (
    <div>
      <span className="text-sm text-alfa-gray-500">Срок</span>
      <div
        className={`mt-1 flex items-center rounded-2xl bg-alfa-gray-100 px-4 h-14 border-2 transition focus-within:bg-surface ${
          error ? 'border-alfa-red' : 'border-transparent focus-within:border-ink/60'
        }`}
      >
        <input
          inputMode="numeric"
          aria-label="Срок в месяцах"
          value={value || ''}
          onChange={(e) => onChange(Number(e.target.value.replace(/\D/g, '').slice(0, 3)))}
          className="flex-1 min-w-0 bg-transparent outline-none text-xl font-semibold"
        />
        <span className="text-xl font-semibold text-alfa-gray-500">{monthsWord(value)}</span>
      </div>
      {min === max ? (
        // У краткосрочного кредита срок один, ползунок не нужен.
        <p className="mt-2 text-sm text-alfa-gray-500">Срок по этому продукту фиксированный: {formatMonths(max)}</p>
      ) : (
        <>
          <input
            type="range"
            min={min}
            max={max}
            step={1}
            value={clamp(value, min, max)}
            onChange={(e) => onChange(Number(e.target.value))}
            className="mt-3 w-full accent-alfa-red"
          />
          <div className="flex justify-between text-sm text-alfa-gray-500">
            <span>{formatMonths(min)}</span>
            <span>{formatMonths(max)}</span>
          </div>
        </>
      )}
      <ErrorText>{error}</ErrorText>
    </div>
  );
}

// Цель кредита: свободный текст и шаблоны, которые подставляют готовую формулировку.
function PurposeField({ value, onChange, templates, error }) {
  const list = templates.filter((t) => t !== 'Другое');

  return (
    <div>
      <span className="text-sm text-alfa-gray-500">Выберите шаблон или опишите своими словами</span>
      <div className="mt-2 flex flex-wrap gap-2">
        {list.map((t) => {
          const active = value.trim() === t;
          return (
            <button
              key={t}
              type="button"
              onClick={() => onChange(t)}
              aria-pressed={active}
              className={`rounded-full px-4 h-10 font-medium transition ${
                active ? 'bg-alfa-black text-white' : 'bg-alfa-gray-100 hover:bg-alfa-gray-50'
              }`}
            >
              {t}
            </button>
          );
        })}
      </div>
      <textarea
        value={value}
        onChange={(e) => onChange(e.target.value)}
        rows={4}
        maxLength={PURPOSE_MAX}
        aria-label="На что нужны деньги"
        placeholder="Например, закупка партии товара к сезону у нового поставщика"
        className={`mt-4 w-full resize-y rounded-2xl bg-alfa-gray-100 px-4 py-3 text-lg outline-none border-2 transition focus:bg-surface ${
          error ? 'border-alfa-red' : 'border-transparent focus:border-ink/60'
        }`}
      />
      <div className="flex justify-between gap-4">
        <ErrorText>{error}</ErrorText>
        <span className="mt-1 ml-auto text-sm text-alfa-gray-500">
          {value.length} / {PURPOSE_MAX}
        </span>
      </div>
    </div>
  );
}

function ErrorText({ children }) {
  if (!children) return null;
  return <p className="mt-1 text-sm text-alfa-red-dark">{children}</p>;
}

function Row({ label, value }) {
  return (
    <div className="flex justify-between gap-4">
      <dt className="text-alfa-gray-500">{label}</dt>
      <dd className="font-semibold text-right">{value}</dd>
    </div>
  );
}

// Бизнес-ошибки 422 приходят строкой. Подсвечиваем поле, к которому они относятся.
function errorField(message) {
  if (/согласи/i.test(message)) return { agree: message };
  if (/[Сс]умм/.test(message)) return { amount: message };
  if (/[Сс]рок/.test(message)) return { term_months: message };
  return {};
}

function formatRate(rate) {
  return Number(rate).toLocaleString('ru-RU', { maximumFractionDigits: 2 });
}

function formatDate(iso) {
  return new Date(iso).toLocaleDateString('ru-RU');
}

function clamp(n, min, max) {
  return Math.min(max, Math.max(min, n));
}

// Аннуитетный платёж: P = S * r / (1 - (1 + r)^-n), r это месячная ставка.
function monthlyPayment(amount, yearRate, months) {
  const r = yearRate / 100 / 12;
  if (!amount || !months) return 0;
  return Math.round((amount * r) / (1 - Math.pow(1 + r, -months)));
}

function formatRub(n) {
  return `${Math.round(n).toLocaleString('ru-RU')} ₽`;
}

function formatMonths(n) {
  return `${n} ${monthsWord(n)}`;
}

function monthsWord(n) {
  const mod10 = n % 10;
  const mod100 = n % 100;
  if (mod10 === 1 && mod100 !== 11) return 'месяц';
  if (mod10 >= 2 && mod10 <= 4 && (mod100 < 12 || mod100 > 14)) return 'месяца';
  return 'месяцев';
}
