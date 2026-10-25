import { useEffect, useState } from 'react';
import {
  getApplication,
  sendInfo,
  acceptOffer,
  declineOffer,
  signApplication,
  fieldErrors,
} from '../api/client';
import { STAGES, statusLabel, shouldPoll } from '../api/statuses';
import AssistantDock from '../components/AssistantDock';
import AssistantPanel from '../components/AssistantPanel';
import DecisionFactors from '../components/DecisionFactors';
import { launchConfetti } from '../utils/confetti';

const POLL_MS = 2000;

// Шаги трекера по статусам API v0.4. statuses: какие статусы заявки относятся к шагу.
// Шаг ручной проверки показываем, только если заявка через неё проходила.
const STEPS = [
  { title: 'Заявка отправлена', statuses: ['draft', 'submitted'] },
  { title: 'Оценка риска', statuses: ['scored'] },
  { title: 'Проверка специалистом', statuses: ['manual_review'], optional: true },
  { title: 'Решение', statuses: ['approved', 'counter_offer', 'info_requested', 'rejected', 'cancelled'] },
  { title: 'Подписание', statuses: ['signing'] },
  { title: 'Деньги на счёте', statuses: ['issued'] },
];

function stepsFor(app) {
  const reviewed = app.status === 'manual_review' || app.events?.some((e) => e.status === 'manual_review');
  return STEPS.filter((s) => !s.optional || reviewed);
}

// Что сейчас происходит, человеческим языком.
const STATUS_HINTS = {
  draft: 'Заявка сохранена как черновик.',
  submitted: 'Заявка у нас, проверяем данные о компании и оцениваем риск.',
  scored: 'Оценка риска готова, готовим решение.',
  manual_review: 'Заявку смотрит кредитный специалист. Решение появится здесь, страницу можно не обновлять.',
  approved: 'Банк одобрил кредит. Проверьте условия и примите предложение.',
  counter_offer: 'Банк может выдать кредит на других условиях. Сравните их с вашей заявкой.',
  info_requested: 'Чтобы принять решение, банку не хватает данных. Заполните их ниже.',
  rejected: 'К сожалению, сейчас банк не может выдать кредит.',
  signing: 'Осталось подписать договор.',
  issued: 'Кредит выдан, деньги поступят на расчётный счёт.',
  cancelled: 'Вы отказались от предложения. Можно подать новую заявку в любой момент.',
};

// Экран статуса заявки. Опрашивает сервер, пока заявка в обработке,
// и показывает решение и следующее действие клиента.
export default function ApplicationStatus({ application: initial, productName, product, onBack }) {
  const [app, setApp] = useState(initial);
  const [pollError, setPollError] = useState('');

  const polling = shouldPoll(app.status);

  useEffect(() => {
    if (!polling) return;
    const timer = setInterval(async () => {
      try {
        setApp(await getApplication(app.id));
        setPollError('');
      } catch (e) {
        setPollError(e.message);
      }
    }, POLL_MS);
    return () => clearInterval(timer);
  }, [polling, app.id]);

  // Конфетти при одобрении и после подписания (статус issued). Один раз на заявку и статус,
  // и только если это случилось только что, а не при открытии старой заявки из списка.
  useEffect(() => {
    if (app.status !== 'approved' && app.status !== 'issued') return;
    const key = `confetti-${app.id}-${app.status}`;
    const event = [...(app.events || [])].reverse().find((e) => e.status === app.status);
    const fresh = event && Date.now() - new Date(event.created_at).getTime() < 5 * 60 * 1000;
    try {
      if (!fresh || sessionStorage.getItem(key)) return;
      sessionStorage.setItem(key, '1');
    } catch {
      if (!fresh) return;
    }
    launchConfetti();
  }, [app.status, app.id, app.events]);

  // Ассистент отвечает по решению, поэтому появляется, когда решение уже есть.
  const assistant = app.decision ? (
    <AssistantPanel
      key={app.status}
      title="Вопросы по решению?"
      subtitle="Ассистент объяснит условия и подскажет, что делать дальше"
      placeholder="Ваш вопрос"
      suggestions={['Почему такое решение?', 'Как повысить шансы?', 'Когда придут деньги?']}
      context={{ screen: 'status', application: app, product }}
    />
  ) : null;

  return (
    <AssistantDock panel={assistant}>
      <main className="mx-auto max-w-6xl px-4 py-10">
        <button onClick={onBack} className="text-alfa-gray-500 hover:text-ink">
          ← Все продукты
        </button>
        <div className="mt-4 flex flex-wrap items-baseline justify-between gap-2">
          <h1 className="text-3xl font-bold">Заявка № {shortId(app.id)}</h1>
          <span className="text-alfa-gray-500">
            {productName ? `${productName} · ` : ''}
            {formatRub(app.amount)} на {formatMonths(app.term_months)}
          </span>
        </div>

        <div className="mt-8 grid gap-6 lg:grid-cols-[320px_1fr] items-start">
          <Tracker app={app} polling={polling} />

          <div className="space-y-6 min-w-0">
            <section className="rounded-3xl bg-surface p-6">
              <p className="text-sm text-alfa-gray-500">Сейчас</p>
              <h2 className="mt-1 text-2xl font-bold">{statusLabel(app.status)}</h2>
              <p className="mt-2 text-lg">{STATUS_HINTS[app.status]}</p>
              {pollError && (
                <p role="alert" className="mt-4 rounded-xl bg-alfa-red/10 px-4 py-3 text-sm text-alfa-red-dark">
                  {pollError}. Пробуем ещё раз…
                </p>
              )}
            </section>

            <Outcome app={app} product={product} onChange={setApp} onBack={onBack} />

          </div>
        </div>
      </main>
    </AssistantDock>
  );
}

// --- Трекер ---

function Tracker({ app, polling }) {
  const steps = stepsFor(app);
  const current = stepIndex(steps, app.status);
  const finishedBad = app.status === 'rejected' || app.status === 'cancelled';
  const now = useNow(app.status === 'manual_review');
  const eta = etaFor(app, now);

  return (
    <section className="rounded-3xl bg-surface p-6 lg:sticky lg:top-6">
      <div className="flex items-baseline justify-between gap-3">
        <h2 className="text-lg font-bold">Ход заявки</h2>
        <span className="text-sm text-alfa-gray-500">
          Шаг {Math.min(current + 1, steps.length)} из {steps.length}
        </span>
      </div>
      {eta && (
        <p className={`fade-up mt-3 flex items-center gap-2 rounded-2xl px-4 py-3 text-sm font-medium ${eta.done ? 'bg-green-50 text-green-900 dark:bg-green-500/10 dark:text-green-200' : 'bg-alfa-gray-50'}`}>
          <span aria-hidden="true">{eta.done ? '✓' : '◷'}</span>
          {eta.text}
        </p>
      )}
      <ol className="mt-5">
        {steps.map((step, i) => {
          const done = i < current || (i === current && !polling && !finishedBad && app.status === 'issued');
          const active = i === current && !done;
          const time = stepTime(app.events, step.statuses);
          const last = i === steps.length - 1;
          // Отрезок после текущего шага «бежит», пока заявка в работе или ждёт следующего шага.
          const flowing = i === current && !done && !finishedBad;
          return (
            <li key={step.title} className="relative flex gap-4 pb-6 last:pb-0">
              {!last && (
                <span className="absolute left-[11px] top-7 bottom-1 w-0.5 overflow-hidden rounded-full bg-alfa-gray-100">
                  {i < current && <span className="track-fill absolute inset-0 bg-alfa-red" style={{ animationDelay: `${i * 150}ms` }} />}
                  {flowing && <span className="track-flow absolute inset-0 opacity-60" />}
                </span>
              )}
              <StepDot done={done} active={active} bad={active && finishedBad} pulse={active && !finishedBad && (polling || app.status === 'manual_review')} />
              <div className="min-w-0">
                <p className={`font-medium ${i > current ? 'text-alfa-gray-500' : ''}`}>{step.title}</p>
                {time && <p className="text-sm text-alfa-gray-500">{formatTime(time)}</p>}
              </div>
            </li>
          );
        })}
      </ol>

      {app.events?.length > 0 && (
        <details className="mt-6 border-t border-alfa-gray-100 pt-4">
          <summary className="cursor-pointer text-sm font-medium text-alfa-gray-500 hover:text-ink">
            Подробная история
          </summary>
          <ul className="mt-3 space-y-2 text-sm">
            {app.events.map((e, i) => (
              <li key={i} className="flex gap-3">
                <span className="shrink-0 text-alfa-gray-500 tabular-nums">{formatTime(e.created_at)}</span>
                <span>{STAGES[e.status] || statusLabel(e.status)}</span>
              </li>
            ))}
          </ul>
        </details>
      )}
    </section>
  );
}

// Текущее время, которое обновляется раз в 10 секунд, пока active. Нужно для обратного отсчёта.
function useNow(active) {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    if (!active) return;
    const timer = setInterval(() => setNow(Date.now()), 10000);
    return () => clearInterval(timer);
  }, [active]);
  return now;
}

// Сколько ждать, как в отслеживании доставки. Ручной разбор в демо обычно занимает пару минут,
// поэтому отсчитываем 2 минуты от передачи заявки специалисту.
const REVIEW_MINUTES = 2;

function etaFor(app, now) {
  switch (app.status) {
    case 'draft':
    case 'submitted':
    case 'scored':
      return { text: 'Решение примерно через минуту' };
    case 'manual_review': {
      const since = stepTime(app.events, ['manual_review']);
      const left = since ? Math.ceil((new Date(since).getTime() + REVIEW_MINUTES * 60000 - now) / 60000) : REVIEW_MINUTES;
      if (left >= 2) return { text: `Решение примерно через ${left} ${minutesWord(left)}` };
      if (left === 1) return { text: 'Решение примерно через минуту' };
      return { text: 'Решение вот-вот появится' };
    }
    case 'approved':
    case 'counter_offer':
      return { text: 'Банк ждёт вашего ответа по условиям' };
    case 'info_requested':
      return { text: 'Банк ждёт от вас данные' };
    case 'signing':
      return { text: 'Осталось подписать договор, и деньги в пути' };
    case 'issued':
      return { text: 'Деньги поступят на счёт в течение дня', done: true };
    default:
      return null;
  }
}

function minutesWord(n) {
  const m10 = n % 10;
  const m100 = n % 100;
  if (m10 === 1 && m100 !== 11) return 'минуту';
  if (m10 >= 2 && m10 <= 4 && (m100 < 12 || m100 > 14)) return 'минуты';
  return 'минут';
}

function StepDot({ done, active, bad, pulse }) {
  if (done) {
    return (
      <span className="relative z-10 h-6 w-6 shrink-0 rounded-full bg-alfa-red text-white text-xs font-bold flex items-center justify-center">
        ✓
      </span>
    );
  }
  if (active) {
    return (
      <span className="relative z-10 h-6 w-6 shrink-0 flex items-center justify-center">
        {pulse && <span className="absolute inset-0 rounded-full bg-alfa-red/30 animate-ping" />}
        <span className={`relative h-6 w-6 rounded-full border-[6px] ${bad ? 'border-alfa-gray-500' : 'border-alfa-red'} bg-surface`} />
      </span>
    );
  }
  return <span className="relative z-10 h-6 w-6 shrink-0 rounded-full border-2 border-alfa-gray-100 bg-surface" />;
}

// --- Решение и действия клиента ---

// Что может сделать клиент, решает next_action с бэка: accept_or_decline, provide_info, sign,
// wait_review, submit или none. Статус нужен только для текста и вида панели.
function Outcome({ app, product, onChange, onBack }) {
  const d = app.decision;
  if (app.next_action === 'accept_or_decline') {
    return app.status === 'counter_offer' ? (
      <Offer app={app} product={product} onChange={onChange} title="Сравните условия" compare />
    ) : (
      <Offer app={app} product={product} onChange={onChange} title="Условия кредита" />
    );
  }
  if (app.next_action === 'provide_info') return <InfoRequest app={app} onChange={onChange} />;
  if (app.next_action === 'sign') return <Signing app={app} onChange={onChange} />;

  switch (app.status) {
    case 'rejected':
      return (
        <Panel>
          <DecisionFactors app={app} product={product} title="Что повлияло на решение" />
          {d?.next_steps && <NextSteps text={d.next_steps} />}
          <button onClick={onBack} className={secondaryButton + ' mt-6'}>
            Посмотреть другие продукты
          </button>
        </Panel>
      );
    case 'issued':
      return (
        <Panel>
          <div className="flex items-center gap-4">
            <span className="h-14 w-14 shrink-0 rounded-full bg-green-100 text-green-700 dark:bg-green-500/15 dark:text-green-300 text-2xl flex items-center justify-center">
              ✓
            </span>
            <div>
              <h2 className="text-xl font-bold">Готово, кредит выдан</h2>
              <p className="text-alfa-gray-500">Деньги поступят на расчётный счёт в течение дня</p>
            </div>
          </div>
          {d && <Terms decision={d} />}
          <button onClick={onBack} className={secondaryButton + ' mt-6'}>
            На главную
          </button>
        </Panel>
      );
    case 'cancelled':
      return (
        <Panel>
          <button onClick={onBack} className={primaryButton}>
            Подобрать другой кредит
          </button>
        </Panel>
      );
    case 'manual_review':
      return (
        <Panel>
          <DecisionFactors app={app} product={product} title="Что учтёт специалист" adviceTitle="Что можно сделать уже сейчас" />
          {d?.next_steps && <NextSteps text={d.next_steps} />}
        </Panel>
      );
    default:
      return null;
  }
}

function Offer({ app, product, onChange, title, compare = false }) {
  const d = app.decision;
  const [loading, setLoading] = useState(null);
  const [error, setError] = useState('');

  async function act(kind) {
    setError('');
    setLoading(kind);
    try {
      onChange(kind === 'accept' ? await acceptOffer(app.id) : await declineOffer(app.id));
    } catch (e) {
      setError(e.message);
    } finally {
      setLoading(null);
    }
  }

  if (!d) return null;
  return (
    <Panel>
      <h2 className="text-xl font-bold">{title}</h2>

      {compare ? (
        <div className="mt-5 grid gap-3 sm:grid-cols-2">
          <TermsBox label="Вы просили" amount={app.amount} term={app.term_months} muted />
          <TermsBox
            label="Мы предлагаем"
            amount={d.approved_amount}
            term={d.term_months}
            rate={d.rate}
            payment={d.monthly_payment}
          />
        </div>
      ) : (
        <Terms decision={d} />
      )}

      <DecisionFactors app={app} product={product} />
      {d.next_steps && <NextSteps text={d.next_steps} />}

      {error && <ErrorBox>{error}</ErrorBox>}
      <div className="mt-6 flex flex-wrap gap-3">
        <button onClick={() => act('accept')} disabled={!!loading} className={primaryButton}>
          {loading === 'accept' ? 'Принимаем…' : 'Принять и перейти к подписанию'}
        </button>
        <button onClick={() => act('decline')} disabled={!!loading} className={secondaryButton}>
          {loading === 'decline' ? 'Отказываемся…' : 'Отказаться'}
        </button>
      </div>
    </Panel>
  );
}

function InfoRequest({ app, onChange }) {
  const request = app.info_request;
  const [values, setValues] = useState({});
  const [errors, setErrors] = useState({});
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(false);

  async function handleSubmit(event) {
    event.preventDefault();
    setError('');
    setErrors({});
    setLoading(true);
    try {
      onChange(await sendInfo(app.id, values));
    } catch (e) {
      if (e.status === 422) setErrors(fieldErrors(e));
      setError(e.message);
    } finally {
      setLoading(false);
    }
  }

  if (!request) return null;
  return (
    <Panel>
      <h2 className="text-xl font-bold">Заполните данные</h2>
      <p className="mt-2">{request.message}</p>
      {app.decision?.next_steps && <NextSteps text={app.decision.next_steps} />}

      <form onSubmit={handleSubmit} noValidate className="mt-5 space-y-4">
        {request.fields.map((f) => f.type === 'boolean' ? (
          <label key={f.key} className="flex gap-3 items-start cursor-pointer rounded-2xl bg-alfa-gray-50 p-4">
            <input
              type="checkbox"
              checked={values[f.key] === true}
              onChange={(e) => setValues((prev) => ({ ...prev, [f.key]: e.target.checked }))}
              className="mt-1 h-5 w-5 accent-alfa-red"
            />
            <span>
              {f.label}
              {f.required && ' *'}
              {errors[f.key] && <span className="block mt-1 text-sm text-alfa-red-dark">{errors[f.key]}</span>}
            </span>
          </label>
        ) : (
          <label key={f.key} className="block">
            <span className="text-sm text-alfa-gray-500">
              {f.label}
              {f.required && ' *'}
            </span>
            <input
              type={f.type === 'file' ? 'file' : 'text'}
              inputMode={f.type === 'number' ? 'numeric' : undefined}
              value={f.type === 'file' ? undefined : formatInput(values[f.key], f.type)}
              onChange={(e) => {
                const v =
                  f.type === 'file'
                    ? e.target.files?.[0]?.name ?? '' // в MVP отправляем только имя файла
                    : f.type === 'number'
                      ? e.target.value.replace(/\D/g, '')
                      : e.target.value;
                setValues((prev) => ({ ...prev, [f.key]: v }));
              }}
              className={`mt-1 w-full min-w-0 rounded-2xl bg-alfa-gray-100 px-4 h-14 text-lg outline-none border-2 transition focus:bg-surface ${
                errors[f.key] ? 'border-alfa-red' : 'border-transparent focus:border-ink/60'
              }`}
            />
            {errors[f.key] && <p className="mt-1 text-sm text-alfa-red-dark">{errors[f.key]}</p>}
          </label>
        ))}
        {error && <ErrorBox>{error}</ErrorBox>}
        <button type="submit" disabled={loading || !requiredFilled(request.fields, values)} className={primaryButton}>
          {loading ? 'Отправляем…' : 'Отправить данные'}
        </button>
      </form>
    </Panel>
  );
}

// Подписание имитируется: код показываем прямо на экране, внешние СМС кейс запрещает.
function Signing({ app, onChange }) {
  const [code, setCode] = useState('');
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(false);

  async function handleSubmit(event) {
    event.preventDefault();
    setError('');
    if (!/^\d{4}$/.test(code)) {
      setError('Введите код из 4 цифр');
      return;
    }
    setLoading(true);
    try {
      onChange(await signApplication(app.id, code));
    } catch (e) {
      setError(fieldErrors(e).code || e.message);
    } finally {
      setLoading(false);
    }
  }

  return (
    <Panel>
      <h2 className="text-xl font-bold">Подписание договора</h2>
      {app.decision && <Terms decision={app.decision} />}

      {app.signing_code && (
        <div className="mt-6 rounded-2xl bg-alfa-gray-50 p-4">
          <p className="text-sm text-alfa-gray-500">Код подтверждения (демо, вместо СМС)</p>
          <p className="mt-1 text-2xl font-bold tracking-[0.3em]">{app.signing_code}</p>
        </div>
      )}

      <form onSubmit={handleSubmit} noValidate className="mt-4 flex flex-wrap gap-3 items-start">
        <input
          inputMode="numeric"
          value={code}
          onChange={(e) => setCode(e.target.value.replace(/\D/g, '').slice(0, 4))}
          placeholder="Код"
          aria-label="Код подтверждения"
          className="w-40 rounded-2xl bg-alfa-gray-100 px-4 h-14 text-xl tracking-[0.3em] placeholder:tracking-normal outline-none border-2 border-transparent focus:border-ink/60 focus:bg-surface"
        />
        <button type="submit" disabled={loading} className={primaryButton}>
          {loading ? 'Подписываем…' : 'Подписать'}
        </button>
      </form>
      {error && <ErrorBox>{error}</ErrorBox>}
    </Panel>
  );
}

// --- Мелкие компоненты ---

const primaryButton =
  'rounded-2xl bg-alfa-red text-white font-semibold px-6 h-14 transition hover:bg-alfa-red-dark disabled:opacity-60 disabled:cursor-wait';
const secondaryButton =
  'rounded-2xl bg-alfa-gray-100 font-semibold px-6 h-14 transition hover:bg-alfa-gray-50 disabled:opacity-60';

function Panel({ children }) {
  return <section className="rounded-3xl bg-surface p-6">{children}</section>;
}

function Terms({ decision: d }) {
  return (
    <dl className="mt-5 grid grid-cols-2 gap-4 sm:grid-cols-4">
      <Big label="Сумма" value={formatRub(d.approved_amount)} />
      <Big label="Срок" value={formatMonths(d.term_months)} />
      <Big label="Ставка" value={d.rate != null ? `${formatRate(d.rate)} %` : '—'} />
      <Big label="Платёж в месяц" value={formatRub(d.monthly_payment)} />
    </dl>
  );
}

function TermsBox({ label, amount, term, rate, payment, muted = false }) {
  return (
    <div className={`rounded-2xl p-4 ${muted ? 'bg-alfa-gray-50' : 'bg-alfa-red/5 ring-2 ring-alfa-red'}`}>
      <p className="text-sm text-alfa-gray-500">{label}</p>
      <p className="mt-1 text-2xl font-bold">{formatRub(amount)}</p>
      <p className="mt-1">на {formatMonths(term)}</p>
      {rate != null && <p className="mt-3 text-sm">Ставка {formatRate(rate)} %</p>}
      {payment != null && <p className="text-sm">Платёж {formatRub(payment)} в месяц</p>}
    </div>
  );
}

function Big({ label, value }) {
  return (
    <div>
      <dt className="text-sm text-alfa-gray-500">{label}</dt>
      <dd className="mt-1 text-xl font-bold">{value}</dd>
    </div>
  );
}

// Обязательные поля дозапроса: флаги документов должны быть отмечены, остальные заполнены.
function requiredFilled(fields, values) {
  return fields.every((f) => !f.required || (f.type === 'boolean' ? values[f.key] === true : String(values[f.key] ?? '').trim() !== ''));
}

function NextSteps({ text }) {
  return (
    <p className="mt-4 rounded-2xl bg-alfa-gray-50 p-4">
      <span className="font-semibold">Что дальше: </span>
      {text}
    </p>
  );
}

function ErrorBox({ children }) {
  return (
    <p role="alert" className="mt-4 rounded-xl bg-alfa-red/10 px-4 py-3 text-sm text-alfa-red-dark">
      {children}
    </p>
  );
}

// --- Вспомогательное ---

function stepIndex(steps, status) {
  const i = steps.findIndex((s) => s.statuses.includes(status));
  return i === -1 ? 0 : i;
}

// Время шага: последнее событие с одним из статусов шага.
function stepTime(events = [], statuses) {
  for (let i = events.length - 1; i >= 0; i--) {
    if (statuses.includes(events[i].status)) return events[i].created_at;
  }
  return null;
}

// UUID длинный, клиенту хватает первых символов.
function shortId(id) {
  return String(id).slice(0, 8).toUpperCase();
}

function formatTime(iso) {
  return new Date(iso).toLocaleTimeString('ru-RU', { hour: '2-digit', minute: '2-digit', second: '2-digit' });
}

function formatRub(value) {
  if (value == null) return '—';
  return `${Math.round(Number(value)).toLocaleString('ru-RU')} ₽`;
}

function formatRate(rate) {
  return Number(rate).toLocaleString('ru-RU', { maximumFractionDigits: 2 });
}

function formatInput(value, type) {
  if (value == null || value === '') return '';
  return type === 'number' ? Number(value).toLocaleString('ru-RU') : value;
}

function formatMonths(n) {
  if (n == null) return '—';
  const mod10 = n % 10;
  const mod100 = n % 100;
  if (mod10 === 1 && mod100 !== 11) return `${n} месяц`;
  if (mod10 >= 2 && mod10 <= 4 && (mod100 < 12 || mod100 > 14)) return `${n} месяца`;
  return `${n} месяцев`;
}
