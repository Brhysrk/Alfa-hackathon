import { useEffect, useState } from 'react';
import { createApplication, submitApplication, fieldErrors, getCompany, getMyCompany, sameProduct } from '../api/client';
import WhatIfCalculator from '../components/WhatIfCalculator';

// Если в каталоге нет лимитов продукта, берём общие.
const DEFAULT_LIMITS = { minAmount: 100000, maxAmount: 30000000, minTerm: 3, maxTerm: 60 };
// Шаблоны цели, если у продукта нет своего списка.
const DEFAULT_PURPOSES = ['Закупка товара', 'Пополнение оборотных средств', 'Зарплата сотрудникам', 'Покупка оборудования'];
const PURPOSE_MAX = 500;

// Форма заявки. Создаёт черновик, сразу отправляет его и вызывает onSubmitted(application).
export default function ApplicationForm({ product, purpose: initialPurpose, onBack, onSubmitted }) {
  const limits = {
    minAmount: Number(product.min_amount ?? DEFAULT_LIMITS.minAmount),
    maxAmount: Number(product.max_amount ?? DEFAULT_LIMITS.maxAmount),
    minTerm: product.min_term_months ?? DEFAULT_LIMITS.minTerm,
    maxTerm: product.max_term_months ?? DEFAULT_LIMITS.maxTerm,
  };
  const purposes = product.purposes ?? [];

  const [amount, setAmount] = useState(clamp(1500000, limits.minAmount, limits.maxAmount));
  const [term, setTerm] = useState(clamp(12, limits.minTerm, limits.maxTerm));
  const [purpose, setPurpose] = useState(initialPurpose ?? '');
  const [inn, setInn] = useState('');
  const [agree, setAgree] = useState(false);

  const [errors, setErrors] = useState({});
  const [formError, setFormError] = useState('');
  const [loading, setLoading] = useState(false);
  // Черновик, который уже создан на сервере. Нужен, чтобы после ошибки 503 отправить его повторно.
  const [draft, setDraft] = useState(null);
  // Демо-компания текущего клиента: ИНН и её типовая заявка.
  const [company, setCompany] = useState(null);
  // Карточка компании по введённому ИНН (GET /companies/{inn}): название, статус, регион.
  const [found, setFound] = useState(null);

  useEffect(() => {
    let alive = true;
    getMyCompany()
      .then((c) => {
        if (!alive || !c) return;
        setCompany(c);
        setInn(c.inn);
        if (sameProduct(c.product_id, product.id)) {
          setAmount(Number(c.amount));
          setTerm(c.term_months);
          setPurpose((p) => p || c.purpose);
        }
        // Если клиент успел нажать «Отправить» до подстановки, старые ошибки уже неверны.
        setErrors((e) => ({ ...e, inn: undefined, amount: undefined, term_months: undefined, purpose: undefined }));
      })
      .catch(() => {});
    return () => {
      alive = false;
    };
  }, [product.id]);

  // Как только ИНН набран полностью, показываем, какая это компания.
  useEffect(() => {
    if (!/^(\d{10}|\d{12})$/.test(inn)) return;
    let alive = true;
    getCompany(inn)
      .then((c) => alive && setFound(c))
      .catch((e) => alive && setFound({ error: e.status === 404 ? 'Компания с таким ИНН не найдена' : e.message }));
    return () => {
      alive = false;
    };
  }, [inn]);
  const companyInfo = found && (found.error || found.inn === inn) ? found : null;

  function validate() {
    const e = {};
    if (!/^(\d{10}|\d{12})$/.test(inn)) e.inn = 'ИНН состоит из 10 цифр для ООО или 12 цифр для ИП';
    if (amount < limits.minAmount || amount > limits.maxAmount) {
      e.amount = `Сумма от ${formatRub(limits.minAmount)} до ${formatRub(limits.maxAmount)}`;
    }
    if (term < limits.minTerm || term > limits.maxTerm) e.term_months = `Срок от ${limits.minTerm} до ${limits.maxTerm} месяцев`;
    if (!purpose.trim()) e.purpose = 'Укажите, на что нужны деньги';
    else if (purpose.length > PURPOSE_MAX) e.purpose = `Не больше ${PURPOSE_MAX} символов`;
    if (!agree) e.agree = 'Нужно согласие на проверку данных';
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
      let app = draft;
      if (!app) {
        app = await createApplication({
          inn,
          product_id: product.id,
          amount: amount.toFixed(2),
          term_months: term,
          purpose: purpose.trim(),
        });
        setDraft(app);
      }
      const submitted = await submitApplication(app.id);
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

  // Любое изменение условий после ошибки 503 создаёт новый черновик.
  // Ошибка у поля пропадает, как только его начинают исправлять.
  function change(setter, field) {
    return (value) => {
      setter(value);
      setDraft(null);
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
      <p className="mt-2 text-alfa-gray-500 text-lg">Заполните заявку, это займёт пару минут.</p>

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
            <div>
              <span className="text-sm text-alfa-gray-500">ИНН</span>
              <TextInput
                value={inn}
                onChange={(v) => change(setInn, 'inn')(v.replace(/\D/g, '').slice(0, 12))}
                inputMode="numeric"
                placeholder="10 цифр для ООО, 12 для ИП"
                invalid={!!errors.inn}
              />
              <ErrorText>{errors.inn}</ErrorText>
              {companyInfo?.error && <p className="mt-2 text-sm text-alfa-red-dark">{companyInfo.error}</p>}
              {companyInfo && !companyInfo.error && (
                <div className="mt-3 rounded-2xl bg-alfa-gray-50 p-4">
                  <p className="font-semibold">{companyInfo.name}</p>
                  <p className="mt-1 text-sm text-alfa-gray-500">
                    {[companyInfo.status, companyInfo.region, companyInfo.reg_date && `с ${formatDate(companyInfo.reg_date)}`]
                      .filter(Boolean)
                      .join(' · ')}
                  </p>
                </div>
              )}
              {company && company.inn !== inn && (
                <button
                  type="button"
                  onClick={() => change(setInn, 'inn')(company.inn)}
                  className="mt-2 text-sm text-alfa-gray-500 underline hover:text-ink"
                >
                  Подставить ИНН {company.name}
                </button>
              )}
            </div>
            <p className="text-sm text-alfa-gray-500">
              Остальное мы узнаем сами по ИНН: данные из ЕГРЮЛ/ЕГРИП, налоговой и бюро кредитных историй. Вводить
              их не нужно.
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

          {rate != null && (
            <WhatIfCalculator
              key={/^(\d{10}|\d{12})$/.test(inn) ? inn : 'no-inn'}
              amount={amount}
              term={term}
              rate={rate}
              product={product}
              inn={/^(\d{10}|\d{12})$/.test(inn) ? inn : null}
              onAmount={(v) => change(setAmount, 'amount')(clamp(v, limits.minAmount, limits.maxAmount))}
            />
          )}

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
            <span className="text-sm">Согласен на проверку данных компании и запрос кредитной истории</span>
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
            {loading ? 'Отправляем…' : draft ? 'Отправить ещё раз' : 'Отправить заявку'}
          </button>
        </aside>
      </form>
    </main>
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
        // У овердрафта срок один, ползунок не нужен.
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

function TextInput({ value, onChange, invalid, ...props }) {
  return (
    <input
      value={value}
      onChange={(e) => onChange(e.target.value)}
      className={`mt-1 w-full rounded-2xl bg-alfa-gray-100 px-4 h-14 text-lg outline-none border-2 transition focus:bg-surface ${
        invalid ? 'border-alfa-red' : 'border-transparent focus:border-ink/60'
      }`}
      {...props}
    />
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
  if (/ИНН|[Кк]омпани/.test(message)) return { inn: message };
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
