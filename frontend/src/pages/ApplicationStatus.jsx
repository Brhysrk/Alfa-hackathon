import { useEffect, useRef, useState } from 'react';
import {
  getApplication,
  submitApplication,
  continueApplication,
  retryApplication,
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
import { navigate } from '../router';
import { launchConfetti } from '../utils/confetti';

const POLL_MS = 2000;

// Этапы конвейера на стороне банка. Их состояние берётся из журнала app.steps (GET /applications/{id}).
const PIPELINE = [
  { key: 'checking', title: 'Проверка заявки' },
  { key: 'enrichment', title: 'Данные о компании' },
  { key: 'scoring', title: 'Оценка риска' },
  { key: 'decision', title: 'Решение' },
];
const PROCESSING = ['submitted', 'checking', 'enrichment', 'scoring'];
// Статусы, в которых заявка прошлой версии (без согласия на запрос в БКИ) продолжается только после согласия клиента.
const CONTINUABLE = ['manual_review', 'approved', 'counter_offer'];
const DEFAULT_CONSENT = 'Я разрешаю банку запросить мою кредитную историю в бюро кредитных историй для рассмотрения этой кредитной заявки.';

// Что сейчас происходит, человеческим языком.
const STATUS_HINTS = {
  draft: 'Заявка сохранена как черновик.',
  submitted: 'Заявка у нас, сейчас начнём проверку. Страницу обновлять не нужно.',
  checking: 'Проверяем, что условия заявки соответствуют продукту.',
  enrichment: 'Запрашиваем данные о компании: реестры, налоговую, суды и кредитную историю.',
  scoring: 'Оцениваем риск и готовим решение.',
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
export default function ApplicationStatus({ application: initial, productName, product, consentText, onBack, onProducts }) {
  const [app, setApp] = useState(initial);
  const [pollError, setPollError] = useState('');
  // Номер версии состояния: ответ опроса применяется, только если за время запроса состояние не менялось
  // (клиент мог нажать «Принять» или «Повторить»), иначе старый ответ затёр бы новое состояние.
  const version = useRef(0);

  function change(next) {
    version.current += 1;
    setApp(next);
  }

  const polling = shouldPoll(app);

  // Следующий запрос стартует после ответа на предыдущий и отменяется при уходе с экрана.
  useEffect(() => {
    if (!polling) return;
    let alive = true;
    let timer;
    async function tick() {
      const seen = version.current;
      try {
        const fresh = await getApplication(app.id);
        if (alive) {
          if (version.current === seen) {
            version.current += 1;
            setApp(fresh);
          }
          setPollError('');
        }
      } catch (e) {
        if (alive) setPollError(e.message);
      }
      if (alive) timer = setTimeout(tick, POLL_MS);
    }
    timer = setTimeout(tick, POLL_MS);
    return () => {
      alive = false;
      clearTimeout(timer);
    };
  }, [polling, app.id]);

  // Конфетти после подписания: один раз на заявку и только если выдача случилась только что, а не при открытии
  // старой заявки из списка.
  useEffect(() => {
    if (app.status !== 'issued') return;
    const key = `confetti-${app.id}`;
    const event = [...(app.events || [])].reverse().find((e) => e.status === 'issued');
    const fresh = event && Date.now() - new Date(event.created_at).getTime() < 5 * 60 * 1000;
    try {
      if (!fresh || sessionStorage.getItem(key)) return;
      sessionStorage.setItem(key, '1');
    } catch {
      if (!fresh) return;
    }
    launchConfetti();
  }, [app.status, app.id, app.events]);

  // Ассистент отвечает по решению, поэтому появляется, когда оно уже есть. Окно справа и кнопка в углу: переписка
  // сохраняется при сворачивании.
  const assistant = app.decision ? (
    <AssistantPanel
      key={app.status}
      title="Вопросы по решению?"
      subtitle="Ассистент объяснит условия и подскажет, что делать дальше"
      placeholder="Например: почему одобрили меньшую сумму?"
      suggestions={['Почему такое решение?', 'Что можно изменить в заявке?']}
      context={{ screen: 'status', application: app }}
    />
  ) : null;

  return (
    <AssistantDock panel={assistant}>
    <main className="mx-auto max-w-6xl px-4 py-10">
      <button onClick={onBack} className="text-alfa-gray-500 hover:text-ink">
        ← Мои заявки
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
            <h2 className="mt-1 text-2xl font-bold">{app.next_action === 'retry_check' ? 'Проверка остановилась' : statusLabel(app.status)}</h2>
            <p className="mt-2 text-lg">{app.next_action === 'retry_check' ? 'Заявка сохранена, проверку можно повторить.' : STATUS_HINTS[app.status]}</p>
            {pollError && (
              <p role="alert" className="mt-4 rounded-xl bg-alfa-red/10 px-4 py-3 text-sm text-alfa-red-dark">
                {pollError}. Пробуем ещё раз…
              </p>
            )}
          </section>

          <Outcome app={app} product={product} onChange={change} onBack={onBack} onProducts={onProducts} consentText={consentText ?? DEFAULT_CONSENT} />
        </div>
      </div>
    </main>
    </AssistantDock>
  );
}

// --- Трекер ---

function Tracker({ app, polling }) {
  const items = trackerItems(app);
  const pending = items.findIndex((item) => item.state !== 'done');
  const current = pending === -1 ? items.length - 1 : pending;
  const hint = trackerHint(app);

  return (
    <section className="rounded-3xl bg-surface p-6 lg:sticky lg:top-6">
      <div className="flex items-baseline justify-between gap-3">
        <h2 className="text-lg font-bold">Ход заявки</h2>
        <span className="text-sm text-alfa-gray-500">
          Шаг {current + 1} из {items.length}
        </span>
      </div>
      {hint && (
        <p className={`fade-up mt-3 flex items-center gap-2 rounded-2xl px-4 py-3 text-sm font-medium ${hint.done ? 'bg-green-50 text-green-900 dark:bg-green-500/10 dark:text-green-200' : 'bg-alfa-gray-50'}`}>
          <span aria-hidden="true">{hint.done ? '✓' : '◷'}</span>
          {hint.text}
        </p>
      )}
      <ol className="mt-5">
        {items.map((item, i) => {
          const last = i === items.length - 1;
          return (
            <li key={item.title} className="relative flex gap-4 pb-6 last:pb-0">
              {!last && (
                // Пройденный отрезок заполняется сверху вниз, текущий «бежит», пока заявка в работе.
                <span className="absolute left-[11px] top-7 bottom-1 w-0.5 overflow-hidden rounded-full bg-alfa-gray-100">
                  {item.state === 'done' && <span className="track-fill absolute inset-0 bg-alfa-red" style={{ animationDelay: `${i * 150}ms` }} />}
                  {item.state === 'active' && polling && <span className="track-flow absolute inset-0 opacity-60" />}
                </span>
              )}
              <StepDot state={item.state} pulse={item.state === 'active' && polling} />
              <div className="min-w-0">
                <p className={`font-medium ${item.state === 'pending' ? 'text-alfa-gray-500' : ''}`}>{item.title}</p>
                {item.text && item.state !== 'pending' && <p className="text-sm text-alfa-gray-500">{item.text}</p>}
                {item.time && <p className="text-sm text-alfa-gray-500">{formatTime(item.time)}</p>}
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

// Подсказка над трекером: чего ждёт заявка. Сроков не обещаем: решение зависит от источников и от специалиста.
function trackerHint(app) {
  if (app.next_action === 'retry_check') return { text: 'Проверка остановилась, её можно повторить' };
  switch (app.status) {
    case 'submitted':
    case 'checking':
    case 'enrichment':
    case 'scoring':
    case 'scored':
      return { text: 'Проверяем заявку, обычно это занимает меньше минуты' };
    case 'manual_review':
      return { text: 'Заявку смотрит специалист: решение появится здесь' };
    case 'approved':
    case 'counter_offer':
      return { text: 'Банк ждёт вашего ответа по условиям' };
    case 'info_requested':
      return { text: 'Банк ждёт от вас данные' };
    case 'signing':
      return { text: 'Осталось подписать договор' };
    case 'issued':
      return { text: 'Деньги поступят на счёт в течение дня', done: true };
    default:
      return null;
  }
}

// Строки трекера: этапы конвейера из журнала, затем проверка специалистом, подписание и выдача.
// state: done, active, failed, pending или bad (заявка закрыта).
function trackerItems(app) {
  const byStep = Object.fromEntries((app.steps ?? []).map((s) => [s.step, s]));
  const processing = PROCESSING.includes(app.status);
  const stopped = app.next_action === 'retry_check';
  const items = [
    { title: 'Заявка отправлена', state: app.status === 'draft' ? 'pending' : 'done', time: app.events?.find((e) => e.status === 'submitted')?.created_at },
  ];
  let activeAssigned = false;
  for (const stage of PIPELINE) {
    const step = byStep[stage.key];
    // Пока идёт повтор, сбой прошлого запуска не показываем: он уже не актуален.
    if (step && !(step.status === 'failed' && processing && !stopped)) {
      items.push({ title: stage.title, state: step.status === 'ok' ? 'done' : 'failed', text: step.text, time: step.finished_at });
    } else if (processing && !stopped && !activeAssigned) {
      activeAssigned = true;
      items.push({ title: stage.title, state: 'active' });
    } else {
      items.push({ title: stage.title, state: !processing && app.status !== 'draft' ? 'done' : 'pending' });
    }
  }
  const reviewed = app.status === 'manual_review' || app.events?.some((e) => e.status === 'manual_review');
  if (reviewed) {
    items.push({ title: 'Проверка специалистом', state: app.status === 'manual_review' ? 'active' : 'done', time: eventTime(app.events, 'manual_review') });
  }
  if (app.status === 'rejected' || app.status === 'cancelled') {
    items.push({
      title: app.status === 'rejected' ? 'Отказ по заявке' : 'Вы отказались от предложения',
      state: 'bad',
      time: eventTime(app.events, app.status),
    });
  } else {
    const signed = app.status === 'issued';
    items.push({ title: 'Подписание', state: signed ? 'done' : app.status === 'signing' ? 'active' : 'pending', time: eventTime(app.events, 'signing') });
    items.push({ title: 'Деньги на счёте', state: signed ? 'done' : 'pending', time: signed ? eventTime(app.events, 'issued') : null });
  }
  return items;
}

function StepDot({ state, pulse }) {
  if (state === 'done') {
    return (
      <span className="relative z-10 h-6 w-6 shrink-0 rounded-full bg-alfa-red text-white text-xs font-bold flex items-center justify-center">
        ✓
      </span>
    );
  }
  if (state === 'failed') {
    return (
      <span
        role="img"
        aria-label="Этап не выполнен"
        className="relative z-10 h-6 w-6 shrink-0 rounded-full bg-alfa-red-dark text-white text-xs font-bold flex items-center justify-center"
      >
        !
      </span>
    );
  }
  if (state === 'active' || state === 'bad') {
    return (
      <span className="relative z-10 h-6 w-6 shrink-0 flex items-center justify-center">
        {pulse && <span className="absolute inset-0 rounded-full bg-alfa-red/30 animate-ping" />}
        <span className={`relative h-6 w-6 rounded-full border-[6px] ${state === 'bad' ? 'border-alfa-gray-500' : 'border-alfa-red'} bg-surface`} />
      </span>
    );
  }
  return <span className="relative z-10 h-6 w-6 shrink-0 rounded-full border-2 border-alfa-gray-100 bg-surface" />;
}

// --- Решение и действия клиента ---

// Что может сделать клиент, решает next_action с бэка: accept_or_decline, provide_info, sign,
// wait_review, submit или none. Статус нужен только для текста и вида панели.
function Outcome({ app, product, onChange, onBack, onProducts, consentText }) {
  const d = app.decision;
  if (app.next_action === 'retry_check') return <RetryCheck app={app} onChange={onChange} consentText={consentText} />;
  if (app.next_action === 'submit') return <DraftPanel app={app} onChange={onChange} consentText={consentText} />;
  if ((app.consent_required || app.recalculation_required) && CONTINUABLE.includes(app.status)) {
    return <ContinuePanel app={app} onChange={onChange} consentText={consentText} />;
  }
  if (app.next_action === 'accept_or_decline') {
    return app.status === 'counter_offer' ? (
      <Offer app={app} product={product} onChange={onChange} title="Сравните условия" compare />
    ) : (
      <Offer app={app} product={product} onChange={onChange} title="Условия кредита" />
    );
  }
  if (app.next_action === 'provide_info') return <InfoRequest app={app} onChange={onChange} consentText={consentText} />;
  if (app.next_action === 'sign') return <Signing app={app} onChange={onChange} />;

  switch (app.status) {
    case 'rejected':
      return (
        <Panel>
          <DecisionFactors app={app} product={product} title="Что повлияло на решение" />
          {d?.next_steps && <NextSteps text={d.next_steps} />}
          <button onClick={onProducts} className={secondaryButton + ' mt-6'}>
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
            К моим заявкам
          </button>
        </Panel>
      );
    case 'cancelled':
      return (
        <Panel>
          <button onClick={onProducts} className={primaryButton}>
            Подобрать другой кредит
          </button>
          <button onClick={() => navigate(newApplicationPath(app))} className={secondaryButton + ' ml-3'}>
            Подать новую заявку с теми же параметрами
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

// Сбой источника данных или модели: введённое сохранено, повтор запрашивает только недостающее.
function RetryCheck({ app, onChange, consentText }) {
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const [agree, setAgree] = useState(false);
  const failed = [...(app.steps ?? [])].reverse().find((s) => s.status === 'failed');
  const needsConsent = app.consent_required;

  async function retry() {
    setError('');
    setLoading(true);
    try {
      onChange(await retryApplication(app.id, { consent: needsConsent && agree }));
    } catch (e) {
      setError(e.message);
    } finally {
      setLoading(false);
    }
  }

  return (
    <Panel>
      <h2 className="text-xl font-bold">Проверку нужно повторить</h2>
      <p className="mt-2">{failed?.text ?? 'Не удалось завершить проверку заявки.'}</p>
      <p className="mt-2 text-alfa-gray-500">
        Заявка и введённые данные сохранены. Данные, которые уже получены, повторно не запрашиваются.
      </p>
      {needsConsent && <ConsentCheckbox text={consentText} checked={agree} onChange={setAgree} />}
      {error && <ErrorBox>{error}</ErrorBox>}
      <button onClick={retry} disabled={loading || (needsConsent && !agree)} className={primaryButton + ' mt-6'}>
        {loading ? 'Повторяем…' : 'Повторить проверку'}
      </button>
    </Panel>
  );
}

function Offer({ app, product, onChange, title, compare = false }) {
  const d = app.decision;
  const [loading, setLoading] = useState(null);
  const [error, setError] = useState('');
  const [conflict, setConflict] = useState(false);

  async function act(kind) {
    setError('');
    setConflict(false);
    setLoading(kind);
    try {
      onChange(kind === 'accept' ? await acceptOffer(app.id) : await declineOffer(app.id));
    } catch (e) {
      setError(e.message);
      // 409 при принятии: лимит клиента изменился (другие принятые кредиты) или условия выданы по прежним правилам.
      setConflict(e.status === 409);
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
        {conflict && (
          <button onClick={() => navigate(newApplicationPath(app))} className={secondaryButton}>
            Подать новую заявку с теми же параметрами
          </button>
        )}
      </div>
    </Panel>
  );
}

function InfoRequest({ app, onChange, consentText }) {
  const request = app.info_request;
  const [values, setValues] = useState({});
  const [agree, setAgree] = useState(false);
  const needsConsent = app.consent_required;
  const [errors, setErrors] = useState({});
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(false);

  async function handleSubmit(event) {
    event.preventDefault();
    setError('');
    setErrors({});
    setLoading(true);
    try {
      onChange(await sendInfo(app.id, values, { consent: needsConsent && agree }));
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
        {needsConsent && <ConsentCheckbox text={consentText} checked={agree} onChange={setAgree} />}
        {error && <ErrorBox>{error}</ErrorBox>}
        <button
          type="submit"
          disabled={loading || !requiredFilled(request.fields, values) || (needsConsent && !agree)}
          className={primaryButton}
        >
          {loading ? 'Отправляем…' : 'Отправить данные'}
        </button>
      </form>
    </Panel>
  );
}

// Черновик: заявка создана, но не отправлена. Править и отправлять её удобнее в форме, она открывается с условиями черновика.
function DraftPanel({ app, onChange, consentText }) {
  const [agree, setAgree] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');

  // Заявка прошлой версии (`scored`): оценка рассчитана, но решения нет. Править её нельзя (PATCH только у черновика),
  // отправить на пересчёт с согласием можно: сервер это разрешает.
  if (app.status === 'scored') {
    async function resubmit() {
      setError('');
      setLoading(true);
      try {
        onChange(await submitApplication(app.id, { consent: agree }));
      } catch (e) {
        setError(e.message);
      } finally {
        setLoading(false);
      }
    }
    return (
      <Panel>
        <h2 className="text-xl font-bold">Заявку нужно отправить заново</h2>
        <p className="mt-2">
          Заявка создана в прошлой версии кабинета: оценка есть, а решения и согласия на запрос кредитной истории нет. Условия изменить
          нельзя, но можно отправить заявку на пересчёт или подать новую с теми же параметрами.
        </p>
        <ConsentCheckbox text={consentText} checked={agree} onChange={setAgree} />
        {error && <ErrorBox>{error}</ErrorBox>}
        <div className="mt-6 flex flex-wrap gap-3">
          <button onClick={resubmit} disabled={loading || !agree} className={primaryButton}>
            {loading ? 'Отправляем…' : 'Отправить на пересчёт'}
          </button>
          <button onClick={() => navigate(newApplicationPath(app))} className={secondaryButton}>
            Подать новую заявку с теми же параметрами
          </button>
        </div>
      </Panel>
    );
  }
  return (
    <Panel>
      <h2 className="text-xl font-bold">Заявка ещё не отправлена</h2>
      <p className="mt-2">Условия сохранены. Проверьте их при необходимости, дайте согласие на запрос кредитной истории и отправьте заявку.</p>
      <button
        onClick={() => navigate(`/apply/${encodeURIComponent(app.product_id)}?draft=${encodeURIComponent(app.id)}`)}
        className={primaryButton + ' mt-6'}
      >
        Продолжить оформление
      </button>
    </Panel>
  );
}

// Заявка прошлой версии: условия выданы без согласия на запрос в БКИ и без снимка данных. Согласие задним числом
// не создаётся, поэтому клиент даёт его сейчас, банк собирает данные заново и пересчитывает условия.
function ContinuePanel({ app, onChange, consentText }) {
  const needsConsent = app.consent_required;
  const [agree, setAgree] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');

  async function proceed() {
    setError('');
    setLoading(true);
    try {
      onChange(await continueApplication(app.id, { consent: needsConsent && agree }));
    } catch (e) {
      setError(e.message);
    } finally {
      setLoading(false);
    }
  }

  return (
    <Panel>
      <h2 className="text-xl font-bold">Заявку нужно обновить</h2>
      <p className="mt-2">
        {needsConsent
          ? 'Заявка создана в прошлой версии кабинета: на неё не давалось согласие на запрос кредитной истории, а условия рассчитаны по прежним правилам. Чтобы продолжить, подтвердите согласие: банк заново соберёт данные и пересчитает условия.'
          : 'Условия по заявке рассчитаны по прежним правилам банка. Согласие на запрос кредитной истории у вас уже есть: банк пересчитает условия на сохранённых данных, новое согласие не нужно.'}{' '}
        Выданные ранее условия до этого принять нельзя.
      </p>
      {needsConsent && <ConsentCheckbox text={consentText} checked={agree} onChange={setAgree} />}
      {error && <ErrorBox>{error}</ErrorBox>}
      <div className="mt-6 flex flex-wrap gap-3">
        <button onClick={proceed} disabled={loading || (needsConsent && !agree)} className={primaryButton}>
          {loading ? 'Обновляем…' : needsConsent ? 'Дать согласие и обновить условия' : 'Пересчитать условия'}
        </button>
        <button onClick={() => navigate(newApplicationPath(app))} className={secondaryButton}>
          Подать новую заявку с теми же параметрами
        </button>
      </div>
    </Panel>
  );
}

function ConsentCheckbox({ text, checked, onChange }) {
  return (
    <label className="mt-5 flex gap-3 items-start cursor-pointer rounded-2xl bg-alfa-gray-50 p-4">
      <input type="checkbox" checked={checked} onChange={(e) => onChange(e.target.checked)} className="mt-1 h-5 w-5 accent-alfa-red" />
      <span className="text-sm">{text}</span>
    </label>
  );
}

// Адрес формы с условиями прежней заявки: так можно начать заново, если продолжить её нельзя.
function newApplicationPath(app) {
  const query = new URLSearchParams({ amount: String(Math.round(Number(app.amount))), term: String(app.term_months) });
  if (app.purpose) query.set('purpose', app.purpose);
  return `/apply/${encodeURIComponent(app.product_id)}?${query}`;
}

// Подписание имитируется: код показываем прямо на экране, внешние СМС кейс запрещает.
function Signing({ app, onChange }) {
  const [code, setCode] = useState('');
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(false);
  const [declining, setDeclining] = useState(false);

  // Принятое, но не подписанное предложение занимает лимит клиента: отказ до подписания его освобождает.
  async function decline() {
    setError('');
    setDeclining(true);
    try {
      onChange(await declineOffer(app.id));
    } catch (e) {
      setError(e.message);
    } finally {
      setDeclining(false);
    }
  }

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
      <p className="mt-6 text-sm text-alfa-gray-500">
        Пока договор не подписан, предложение занимает ваш кредитный лимит. Если оно больше не нужно, откажитесь, и лимит освободится.
      </p>
      <button onClick={decline} disabled={declining || loading} className={secondaryButton + ' mt-3'}>
        {declining ? 'Отказываемся…' : 'Отказаться от предложения'}
      </button>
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

// Время этапа: последнее событие с таким статусом.
function eventTime(events = [], status) {
  for (let i = events.length - 1; i >= 0; i--) {
    if (events[i].status === status) return events[i].created_at;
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
