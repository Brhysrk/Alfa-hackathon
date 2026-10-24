// Мок API v0.5: те же функции, что в client.js, но без бэкенда.
// Включается переменной VITE_USE_MOCKS=true; в обоих кабинетах и на входе при этом висит плашка
// «Режим заглушек: данные и решения имитируются» (components/MockBanner.jsx).
//
// Чего мок НЕ делает (и не должен копировать политику банка): не считает допустимый платёж по денежному потоку и
// лимит заёмщика по принятым кредитам, не проверяет ответы источников, не вычисляет применимость модели. Исходы
// записаны с настоящего backend для типовых заявок, суммы встречного пересчитываются по доле от запроса.
// Достоверную проверку политики даёт только настоящий backend (docker compose, docs/decision-policy.md).
//
// Как работает:
// - Логины те же, что у настоящего бэка: demo01…demo12@alfa-demo.test (клиенты) и
//   manager01, manager02@alfa-demo.test (сотрудники банка). Пароль у всех: demo.
// - Компании, их данные и решения по типовой заявке записаны с настоящего бэка (mockData.js).
//   Исход заявки зависит от ИНН: одобрение, встречное предложение, дозапрос, отказ или ручной разбор.
//   Сумму и срок можно менять: платёж и сумма встречного предложения пересчитываются.
// - После submit решение приходит сразу (у настоящего бэка конвейер идёт в фоне). В events остаются этапы
//   submitted, checking, enrichment, scoring, scored, а в steps записан журнал этапов, как у бэка.
// - Компания определяется входом (getMe), ИНН клиент не вводит. Без согласия на запрос в БКИ submit возвращает 422.
// - manual_review ждёт сотрудника: он видит очередь всех заявок и принимает решение (функции bank* внизу).
//   Заявки лежат в localStorage, поэтому клиент и сотрудник могут работать в двух вкладках.
// - Токен только в памяти, как в настоящем клиенте.
import { ApiError, ERROR_MESSAGES } from './errors.js';
import { PERSONAS, PRODUCTS } from './mockData.js';

const PASSWORD = 'demo';
const BANK_USERS = ['manager01@alfa-demo.test', 'manager02@alfa-demo.test'];
const SIGNING_CODE = '1234';
const POLICY = { policy_version: 'demo-0.5.0', policy_status: 'demo_draft' };
const MANUAL_POLICY = 'manual-0.5.0';
const INFO_KEYS = { has_bank_statement: 'boolean', has_financial_statements: 'boolean', declared_revenue: 'number' };
const STATUS_LIST = ['draft', 'submitted', 'checking', 'enrichment', 'scoring', 'scored', 'manual_review', 'approved', 'counter_offer', 'info_requested', 'rejected', 'signing', 'issued', 'cancelled'];
const ALIASES = {
  working_capital: 'OBOR',
  'p-working-capital': 'OBOR',
  investment: 'INV',
  'p-investment': 'INV',
  overdraft: 'OVD',
  'p-overdraft': 'OVD',
  express: 'EXP',
  'p-express': 'EXP',
};
const STORAGE_KEY = 'mock-api-v05';
const CONSENT = {
  version: 'bki-2026-10',
  text: 'Я разрешаю банку запросить мою кредитную историю в бюро кредитных историй для рассмотрения этой кредитной заявки.',
};
const SOURCE_LABELS = {
  crm: 'Клиентское досье банка',
  egrul: 'ЕГРЮЛ / ЕГРИП',
  fns: 'ФНС: налоги и отчётность',
  courts: 'Суды и Федресурс',
  abs_turnover: 'Обороты по счёту (АБС)',
  bki: 'Бюро кредитных историй',
};
const REFERENCE_DATE = '2026-10-19';

// --- Состояние ---

let session = null; // { username, role }
let unauthorizedHandler = null;
let db = load();

function load() {
  try {
    return JSON.parse(localStorage.getItem(STORAGE_KEY)) || { applications: {}, evaluation: 0 };
  } catch {
    return { applications: {}, evaluation: 0 };
  }
}

function save() {
  try {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(db));
  } catch {
    // localStorage недоступен: заявки живут до перезагрузки страницы
  }
}

// Перечитываем хранилище перед каждым запросом: так видны изменения из другой вкладки.
function sync() {
  db = load();
}

const delay = (ms = 250) => new Promise((r) => setTimeout(r, ms));
const now = () => new Date().toISOString();
const money = (n) => (Math.round(Number(n) * 100) / 100).toFixed(2);

function fail(status, detail) {
  if (status === 401) {
    session = null;
    unauthorizedHandler?.();
  }
  throw new ApiError(status, typeof detail === 'string' ? detail : ERROR_MESSAGES[status], { detail });
}

// Ошибка схемы в формате FastAPI, как у настоящего бэка.
function schemaError(field, type, ctx) {
  const detail = [{ type, loc: ['body', field], msg: type, ...(ctx ? { ctx } : {}) }];
  throw new ApiError(422, ERROR_MESSAGES[422], { detail });
}

function requireClient() {
  if (!session) fail(401);
  if (session.role !== 'client') fail(403, 'Доступно только клиенту');
}

function requireBank() {
  if (!session) fail(401);
  if (session.role !== 'bank') fail(403, 'Доступно только сотруднику банка');
}

function persona(inn) {
  return PERSONAS.find((p) => p.inn === inn);
}

function personaByLogin(login) {
  return PERSONAS.find((p) => p.login === login);
}

function product(id) {
  return PRODUCTS.find((p) => p.id === (ALIASES[id] || id));
}

function midRate(prod) {
  return (prod.rate_from + prod.rate_to) / 2;
}

// Аннуитетный платёж, как считает бэк.
function payment(amount, rate, months) {
  const r = rate / 100 / 12;
  return money((amount * r) / (1 - Math.pow(1 + r, -months)));
}

function nextAction(status) {
  return (
    {
      draft: 'submit',
      info_requested: 'provide_info',
      approved: 'accept_or_decline',
      counter_offer: 'accept_or_decline',
      signing: 'sign',
      manual_review: 'wait_review',
    }[status] || 'none'
  );
}

function setStatus(app, status) {
  app.status = status;
  app.next_action = nextAction(status);
  app.events.push({ status, created_at: now() });
}

// Клиент не видит внутренние поля (с подчёркиванием) и журнал сотрудников.
function clientView(app) {
  const view = {};
  for (const [k, v] of Object.entries(app)) if (!k.startsWith('_')) view[k] = v;
  view.steps = (app.steps ?? []).map((step) => Object.fromEntries(Object.entries(step).filter(([k]) => k !== 'details')));
  return structuredClone(view);
}

// Журнал этапов одного прогона конвейера. details видит только сотрудник.
function recordRun(app, { reused = false } = {}) {
  const p = persona(app.inn);
  const start = Date.now();
  const at = (i) => new Date(start + i * 300).toISOString();
  const pending = ['egrul', 'fns', 'courts', 'abs_turnover', 'bki'];
  const sources = Object.keys(SOURCE_LABELS).map((source) => ({
    source,
    label: SOURCE_LABELS[source],
    status: reused || source === 'crm' ? 'reused' : 'ok',
    attempts: reused || source === 'crm' ? 0 : 1,
  }));
  app.steps = [
    ['checking', 'Условия заявки соответствуют продукту, согласие на запрос кредитной истории получено', { product_id: app.product_id }],
    [
      'enrichment',
      reused ? 'Использовали данные, полученные ранее' : `Получили данные: ${pending.map((n) => SOURCE_LABELS[n]).join(', ')}`,
      { sources },
    ],
    ['scoring', 'Оценили риск заявки', { grade: p.scoring?.grade, score: p.scoring?.score }],
    [
      'decision',
      app.decision?.outcome === 'manual_review' ? 'Заявка передана кредитному специалисту' : 'Решение принято',
      { outcome: app.decision?.outcome ?? null },
    ],
  ].map(([step, text, details], i) => ({ step, status: 'ok', text, started_at: at(i), finished_at: at(i + 1), details }));
}

function getOwn(id) {
  const app = db.applications[id];
  if (!app || app.owner_id !== session.username) fail(404, 'Заявка не найдена');
  return app;
}

// --- Авторизация ---

export function onUnauthorized(handler) {
  unauthorizedHandler = handler;
}

export function isLoggedIn() {
  return session !== null;
}

export function logout() {
  session = null;
}

// Восстановление сессии после перезагрузки страницы (клиент хранит логин и роль в sessionStorage).
export function restore(username, role) {
  if (username && role) session = { username, role };
}

export async function login(username, password) {
  await delay();
  const isBank = BANK_USERS.includes(username);
  if ((!isBank && !PERSONAS.some((p) => p.login === username)) || password !== PASSWORD) {
    fail(401, 'Неверный логин или пароль');
  }
  session = { username, role: isBank ? 'bank' : 'client' };
  return { access_token: `mock-${username}`, token_type: 'bearer', expires_in: 3600, role: session.role };
}

// --- Справочники ---

export async function getProducts() {
  await delay();
  return structuredClone(PRODUCTS);
}

export async function getMe() {
  await delay(120);
  if (!session) fail(401);
  if (session.role === 'bank') return { login: session.username, role: 'bank', company: null, last_request: null, consents: {} };
  const p = personaByLogin(session.username);
  const ip = p.type === 'IP';
  return {
    login: p.login,
    role: 'client',
    consents: { bki_request: CONSENT },
    company: {
      client_id: `CL-${p.inn}`,
      inn: p.inn,
      name: p.name,
      legal_form: ip ? 'ИП' : 'ООО',
      registered_at: p.enrichment.egrul.registered_at,
      okved_main: p.enrichment.egrul.okved,
      representative: { full_name: ip ? p.name.replace(/^ИП\s+/, '') : 'Руководитель компании', role: ip ? 'owner' : 'director' },
    },
    last_request: { product_id: p.product_id, amount: p.amount, term_months: p.term_months, purpose: p.purpose },
  };
}

// Ориентировочный лимит по обороту (упрощённо): платёж не больше 40% среднемесячного оборота, срок около 24 месяцев.
// Настоящий backend дополнительно требует покрытия платежей чистым денежным потоком, поэтому цифры могут отличаться.
export async function getOffers() {
  await delay();
  requireClient();
  const p = personaByLogin(session.username);
  const turnover = Number(p.enrichment.fns.revenue_last_year);
  const available = (0.4 * turnover) / 12;
  const [y1, m1] = p.enrichment.egrul.registered_at.split('-').map(Number);
  const [y2, m2] = REFERENCE_DATE.split('-').map(Number);
  const age = (y2 - y1) * 12 + m2 - m1;
  return PRODUCTS.map((prod) => {
    const term = Math.min(Math.max(24, prod.min_term_months), prod.max_term_months);
    const rate = midRate(prod) / 100 / 12;
    let amount = null;
    let reason = null;
    if (age < prod.min_business_age_months) reason = `Бизнес работает меньше ${prod.min_business_age_months} мес.`;
    else if (turnover < Number(prod.min_annual_revenue)) reason = 'Оборот по счёту за год ниже минимума продукта';
    else {
      amount = Math.floor(Math.min((available * (1 - Math.pow(1 + rate, -term))) / rate, Number(prod.max_amount)) / 1000) * 1000;
      if (amount < Number(prod.min_amount)) {
        amount = null;
        reason = 'Оборотов недостаточно для минимальной суммы продукта';
      }
    }
    return {
      product_id: prod.id,
      name: prod.name,
      eligible: amount !== null,
      available_amount: amount === null ? null : money(amount),
      reference_term_months: term,
      rate_from: prod.rate_from,
      reason,
      basis: 'Ориентировочно (заглушка): по доле оборота за 12 месяцев, без денежного потока, реестров и бюро кредитных историй',
    };
  });
}

// --- Заявки клиента ---

function validateTerms(data, partial = false) {
  if (data.inn !== undefined && data.inn !== null) {
    if (typeof data.inn !== 'string' || !/^(\d{10}|\d{12})$/.test(data.inn)) fail(422, 'ИНН должен содержать 10 или 12 цифр');
    if (partial) schemaError('inn', 'extra_forbidden');
  }
  if ((!partial || data.product_id !== undefined) && !product(data.product_id)) fail(422, 'Неизвестный продукт');
  if (!partial || data.purpose !== undefined) {
    const purpose = String(data.purpose ?? '').trim();
    if (!purpose) schemaError('purpose', 'string_too_short', { min_length: 1 });
    if (purpose.length > 500) schemaError('purpose', 'string_too_long', { max_length: 500 });
  }
}

function checkLimits(app) {
  const prod = product(app.product_id);
  const amount = Number(app.amount);
  if (!(amount >= Number(prod.min_amount) && amount <= Number(prod.max_amount))) fail(422, 'Сумма вне условий продукта');
  if (!(app.term_months >= prod.min_term_months && app.term_months <= prod.max_term_months)) fail(422, 'Срок вне условий продукта');
}

export async function createApplication(data) {
  await delay();
  sync();
  requireClient();
  validateTerms(data);
  const own = personaByLogin(session.username);
  if (data.inn && data.inn !== own.inn) fail(403, 'Заявку можно подать только от своей компании');
  const app = {
    id: crypto.randomUUID(),
    owner_id: session.username,
    inn: own.inn,
    product_id: product(data.product_id).id,
    amount: money(data.amount),
    term_months: Number(data.term_months),
    purpose: String(data.purpose).trim(),
    status: 'draft',
    created_at: now(),
    scoring: null,
    decision: null,
    next_action: 'submit',
    events: [{ status: 'draft', created_at: now() }],
    info_request: null,
    signing_code: null,
    consent_required: false,
    steps: [],
    _reviews: [],
  };
  checkLimits(app);
  db.applications[app.id] = app;
  save();
  return clientView(app);
}

export async function listApplications({ limit = 20, offset = 0 } = {}) {
  await delay();
  sync();
  requireClient();
  return Object.values(db.applications)
    .filter((a) => a.owner_id === session.username)
    .sort((a, b) => b.created_at.localeCompare(a.created_at))
    .slice(offset, offset + limit)
    .map(clientView);
}

export async function getApplication(id) {
  await delay(150);
  sync();
  requireClient();
  return clientView(getOwn(id));
}

export async function updateApplication(id, changes) {
  await delay();
  sync();
  requireClient();
  const app = getOwn(id);
  if (app.status !== 'draft') fail(409, 'Изменять можно только черновик');
  validateTerms(changes, true);
  for (const key of ['inn', 'product_id', 'amount', 'term_months', 'purpose']) {
    if (changes[key] === undefined) continue;
    app[key] = key === 'amount' ? money(changes[key]) : key === 'product_id' ? product(changes[key]).id : changes[key];
  }
  checkLimits(app);
  save();
  return clientView(app);
}

// Решение по правилам демо для компании и текущих условий заявки.
function autoDecision(app, outcome, reasons, nextSteps) {
  const prod = product(app.product_id);
  const p = persona(app.inn);
  const decision = { ...POLICY, outcome, reasons, next_steps: nextSteps, applicability: { model_applicable: true, out_of_population: [], note: null } };
  if (outcome === 'approved' || outcome === 'counter_offer') {
    const rate = midRate(prod);
    const amount =
      outcome === 'counter_offer'
        ? Math.max(Number(prod.min_amount), Number(app.amount) * (p.offer_ratio ?? 0.6))
        : Number(app.amount);
    Object.assign(decision, {
      approved_amount: money(amount),
      term_months: app.term_months,
      rate,
      monthly_payment: payment(amount, rate, app.term_months),
      product_id: prod.id,
    });
  }
  if (outcome === 'info_requested') decision.info_request = structuredClone(p.info_request);
  return decision;
}

function applyDecision(app, decision) {
  app.decision = decision;
  app.info_request = decision.info_request ?? null;
  setStatus(app, decision.outcome);
}

export async function submitApplication(id, body = {}) {
  await delay(600);
  sync();
  requireClient();
  const app = getOwn(id);
  if (app.status !== 'draft') {
    // Повторный submit возвращает сохранённый результат без новых событий.
    if (app.events.some((e) => e.status === 'submitted')) return clientView(app);
    fail(409);
  }
  if (body.consent_bki !== true) fail(422, 'Для отправки заявки нужно согласие на запрос в бюро кредитных историй');
  app._consent = { kind: 'bki_request', text_version: CONSENT.version, given_at: now() };
  const p = persona(app.inn);
  setStatus(app, 'submitted');
  for (const stage of ['checking', 'enrichment', 'scoring']) setStatus(app, stage);
  app.scoring = structuredClone(p.scoring);
  setStatus(app, 'scored');
  applyDecision(app, autoDecision(app, p.outcome, p.reasons, p.next_steps));
  recordRun(app);
  save();
  return clientView(app);
}

// В моке источники не отказывают, повторять нечего.
export async function retryApplication(id) {
  await delay();
  sync();
  requireClient();
  const app = getOwn(id);
  if (app.status === 'draft') fail(409, 'Nothing to retry');
  return clientView(app);
}

export async function sendInfo(id, answers) {
  await delay(500);
  sync();
  requireClient();
  const app = getOwn(id);
  if (app.status !== 'info_requested') fail(409);
  const fields = app.info_request?.fields ?? [];
  answers = { ...answers };
  delete answers.consent_bki; // согласие в моке есть у каждой заявки
  const keys = Object.keys(answers);
  for (const key of keys) {
    if (!fields.some((f) => f.key === key)) fail(422, `Поле ${key} не запрашивалось`);
  }
  for (const f of fields) {
    const v = answers?.[f.key];
    if (v === undefined || v === null || v === '') schemaError(f.key, 'missing');
    if (f.type === 'boolean' && v !== true) fail(422, 'Подтвердите получение документа');
    if (f.type === 'number' && !(Number(v) > 0)) fail(422, 'Укажите положительное число');
  }
  app._info = { ...(app._info || {}), ...answers };
  app.info_request = null;
  setStatus(app, 'submitted');
  for (const stage of ['checking', 'enrichment', 'scoring']) setStatus(app, stage);
  setStatus(app, 'scored');
  if (app._bankInfo) {
    // Дозапрос сделал сотрудник: после ответа заявка снова у него.
    app._bankInfo = false;
    applyDecision(app, {
      ...POLICY,
      outcome: 'manual_review',
      reasons: ['Оценка риска или недостаточная кредитная история требуют проверки сотрудником'],
      next_steps: 'Заявка ожидает проверки сотрудником',
    });
  } else {
    const after = persona(app.inn).after_info ?? {
      outcome: 'manual_review',
      reasons: ['Оценка риска или недостаточная кредитная история требуют проверки сотрудником'],
      next_steps: 'Заявка ожидает проверки сотрудником',
    };
    applyDecision(app, autoDecision(app, after.outcome, after.reasons, after.next_steps));
  }
  recordRun(app, { reused: true });
  save();
  return clientView(app);
}

// В моке у всех заявок согласие уже есть, продолжать нечего: так отвечает и backend для заявки с согласием.
export async function continueApplication(id) {
  await delay();
  sync();
  requireClient();
  getOwn(id);
  fail(409, 'Продолжение не требуется: у заявки уже есть согласие или она в другом статусе');
}

export async function acceptOffer(id) {
  await delay();
  sync();
  requireClient();
  const app = getOwn(id);
  if (app.status === 'signing') return clientView(app);
  if (!['approved', 'counter_offer'].includes(app.status)) fail(409);
  app.signing_code = SIGNING_CODE;
  setStatus(app, 'signing');
  save();
  return clientView(app);
}

export async function declineOffer(id) {
  await delay();
  sync();
  requireClient();
  const app = getOwn(id);
  if (app.status === 'cancelled') return clientView(app);
  if (!['approved', 'counter_offer'].includes(app.status)) fail(409);
  setStatus(app, 'cancelled');
  save();
  return clientView(app);
}

export async function signApplication(id, code) {
  await delay(500);
  sync();
  requireClient();
  const app = getOwn(id);
  if (app.status === 'issued') return clientView(app);
  if (app.status !== 'signing') fail(409);
  if (typeof code !== 'string' || code.length !== 4) schemaError('code', 'string_too_short', { min_length: 4 });
  if (code !== SIGNING_CODE) fail(422, 'Неверный демонстрационный код');
  app.signing_code = null;
  setStatus(app, 'issued');
  save();
  return clientView(app);
}

// --- Кабинет сотрудника банка ---

function updatedAt(app) {
  return app.events[app.events.length - 1].created_at;
}

function bankView(app) {
  const p = persona(app.inn);
  return {
    ...clientView(app),
    updated_at: updatedAt(app),
    client: { name: p.name, inn: p.inn, type: p.type },
    enrichment: structuredClone(p.enrichment),
    reviews: structuredClone(app._reviews || []),
    steps: structuredClone(app.steps ?? []),
    sources: Object.keys(SOURCE_LABELS).map((source) => ({
      source,
      label: SOURCE_LABELS[source],
      internal: source === 'crm' || source === 'abs_turnover',
      attempts: [{ attempt: 1, status: 'ok', error: null, duration_ms: 120, requested_at: app.created_at }],
      response: source === 'crm' ? { company: { name: p.name, inn: p.inn } } : (p.enrichment[source] ?? null),
    })),
    consents: app._consent ? [structuredClone(app._consent)] : [],
  };
}

// Обновление данных источников: в моке данные не меняются, фиксируется только запись в журнале.
export async function bankRefreshData(id) {
  await delay(500);
  sync();
  requireBank();
  const app = db.applications[id];
  if (!app) fail(404, 'Заявка не найдена');
  if (app.status !== 'manual_review') fail(409, 'Обновить данные можно только у заявки на ручном рассмотрении');
  recordRun(app, { reused: false });
  app.steps = [
    { step: 'refresh', status: 'ok', text: 'Сотрудник запросил обновление данных источников', started_at: now(), finished_at: now(), details: {} },
    ...app.steps,
  ];
  save();
  return bankView(app);
}

export async function bankListApplications({ status, limit = 20, offset = 0 } = {}) {
  await delay();
  sync();
  requireBank();
  let filter = null;
  if (status !== undefined && status !== null) {
    filter = String(status).split(',').map((s) => s.trim());
    if (!filter.length || filter.some((s) => !STATUS_LIST.includes(s))) fail(422, 'Unknown application status');
  }
  return Object.values(db.applications)
    .filter((a) => (filter ? filter.includes(a.status) : a.status !== 'draft')) // черновики банку не видны
    .sort((a, b) => b.created_at.localeCompare(a.created_at))
    .slice(offset, offset + limit)
    .map((a) => ({
      id: a.id,
      client_name: persona(a.inn).name,
      inn: a.inn,
      product_id: a.product_id,
      amount: a.amount,
      term_months: a.term_months,
      status: a.status,
      grade: a.scoring?.grade ?? null,
      created_at: a.created_at,
      updated_at: updatedAt(a),
    }));
}

export async function bankGetApplication(id) {
  await delay(150);
  sync();
  requireBank();
  const app = db.applications[id];
  if (!app) fail(404, 'Заявка не найдена');
  return bankView(app);
}

// Проверки те же, что у бэка (docs/bank-api.md, раздел «Решение»).
export async function bankDecide(id, body) {
  await delay(500);
  sync();
  requireBank();
  const app = db.applications[id];
  if (!app) fail(404, 'Заявка не найдена');
  if (app.status !== 'manual_review') fail(409, 'Решение можно принять только по заявке на ручном разборе');

  const { outcome, reasons, comment, next_steps: nextSteps, approved_amount: amountIn, term_months: termIn, rate: rateIn, info_request: info, population_exception: exception } = body;
  if (!['approved', 'counter_offer', 'info_requested', 'rejected'].includes(outcome)) schemaError('outcome', 'enum');
  if (!Array.isArray(reasons) || reasons.length === 0) schemaError('reasons', 'too_short');
  if (reasons.some((r) => !String(r).trim())) schemaError('reasons', 'string_too_short', { min_length: 1 });
  if (!comment || !String(comment).trim()) schemaError('comment', 'string_too_short', { min_length: 1 });

  const prod = product(app.product_id);
  const withTerms = outcome === 'approved' || outcome === 'counter_offer';
  const decision = { source: 'bank', outcome, reasons, ...POLICY, manual_policy_version: MANUAL_POLICY };

  if (withTerms) {
    const amount = Number(amountIn ?? app.amount);
    const term = Number(termIn ?? app.term_months);
    const rate = Number(rateIn ?? midRate(prod));
    const same = amount === Number(app.amount) && term === app.term_months && rate === midRate(prod);
    if (outcome === 'approved' && !same) fail(422, 'Одобрение возможно только на запрошенных условиях по базовой ставке; для других условий используйте counter_offer');
    if (outcome === 'counter_offer' && same) fail(422, 'Во встречном предложении хотя бы одно условие должно отличаться от запроса');
    if (amount > Number(app.amount)) fail(422, 'Сумма не может превышать запрошенную');
    if (amount < Number(prod.min_amount)) fail(422, 'Сумма вне условий продукта');
    if (term < prod.min_term_months || term > prod.max_term_months) fail(422, 'Срок вне условий продукта');
    if (rate < prod.rate_from || rate > prod.rate_to) fail(422, 'Ставка вне диапазона продукта');
    Object.assign(decision, {
      approved_amount: money(amount),
      term_months: term,
      rate,
      monthly_payment: payment(amount, rate, term),
      product_id: prod.id,
    });
    if (exception && String(exception).trim()) decision.applicability = { model_applicable: false, exception_basis: String(exception).trim() };
    decision.next_steps =
      nextSteps ||
      (outcome === 'approved'
        ? 'Примите условия, чтобы перейти к подписанию'
        : 'Проверьте новые условия и примите предложение либо откажитесь');
  } else {
    if (amountIn != null || termIn != null || rateIn != null) fail(422, 'Для этого решения сумма, срок и ставка не передаются');
    if (outcome === 'info_requested') {
      const fields = info?.fields;
      if (!info?.message?.trim() || !Array.isArray(fields) || !fields.length) schemaError('info_request', 'missing');
      const keys = fields.map((f) => f.key);
      if (new Set(keys).size !== keys.length) fail(422, 'Поля дозапроса повторяются');
      for (const f of fields) {
        if (INFO_KEYS[f.key] !== f.type) fail(422, `Недопустимое поле дозапроса: ${f.key}`);
      }
      decision.info_request = { message: info.message, fields: fields.map((f) => ({ ...f, required: true })) };
      decision.next_steps = nextSteps || 'Дополните данные и отправьте их на повторную оценку';
      app._bankInfo = true;
    } else {
      if (info) fail(422, 'info_request допустим только для дозапроса');
      decision.next_steps = nextSteps || 'Вы можете посмотреть причины решения и условия других продуктов';
    }
  }

  db.evaluation += 1;
  app._reviews.push({
    employee_id: session.username,
    comment: String(comment).trim(),
    outcome,
    evaluation_id: db.evaluation,
    created_at: now(),
  });
  applyDecision(app, decision);
  save();
  return bankView(app);
}
