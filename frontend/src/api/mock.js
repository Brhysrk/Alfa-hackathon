// Мок API: те же функции, что в client.js, но без бэкенда.
// Включается переменной VITE_USE_MOCKS=true.
//
// Как работает:
// - Вход по демо-аккаунтам ниже. Каждый аккаунт это клиент (client_id),
//   и от client_id зависит исход заявки: одобрение, встречное предложение, дозапрос,
//   отказ, отказ по стоп-фактору или ручной разбор.
// - Аккаунт manager это сотрудник банка (role: 'bank'). Он видит очередь всех заявок
//   и принимает решение по заявкам на ручном разборе (функции bank* внизу файла).
//   Заявки лежат в localStorage, поэтому клиент и сотрудник могут работать в двух вкладках.
// - После отправки заявка проходит этапы по таймеру (каждый этап через пару секунд):
//   submitted -> checking -> enrichment -> scoring -> scored -> исход.
//   Статус пересчитывается при каждом чтении, поэтому страница статуса просто
//   опрашивает getApplication(id) раз в 2 секунды, пока shouldPoll(status) из statuses.js возвращает true.
// - Заявки сохраняются в localStorage, токен только в памяти (как в настоящем клиенте).
import { ApiError, ERROR_MESSAGES } from './errors.js';
import { STAGES } from './statuses.js';

// --- Демо-аккаунты. Пароль у всех: demo ---

export const DEMO_ACCOUNTS = [
  {
    username: 'romashka',
    client_name: 'ООО «Ромашка Логистик»',
    client_type: 'OOO',
    client_id: 'c-1',
    outcome: 'approved',
    title: 'ООО «Ромашка Логистик», основной демо-сценарий до выдачи',
  },
  {
    username: 'retail',
    client_name: 'ООО «Полка»',
    client_type: 'OOO',
    client_id: 'c-2',
    outcome: 'counter_offer',
    title: 'ООО «Полка», розница, просит сумму выше выручки',
  },
  {
    username: 'nodata',
    client_name: 'ИП Орлов Д. В.',
    client_type: 'IP',
    client_id: 'c-3',
    outcome: 'info_requested',
    title: 'ИП Орлов, выручка по выписке расходится с анкетой',
  },
  {
    username: 'newbie',
    client_name: 'ООО «Старт»',
    client_type: 'OOO',
    client_id: 'c-4',
    outcome: 'rejected',
    title: 'ООО «Старт», 4 месяца работы, просрочки в БКИ',
  },
  {
    username: 'review',
    client_name: 'ИП Смирнова А. С.',
    client_type: 'IP',
    client_id: 'c-5',
    outcome: 'manual_review',
    title: 'ИП Смирнова, кофейня, тонкая кредитная история: решает специалист',
  },
  {
    username: 'bankrupt',
    client_name: 'ООО «Закат»',
    client_type: 'OOO',
    client_id: 'c-6',
    outcome: 'stop_factor',
    title: 'ООО «Закат», в процессе ликвидации: отказ до скоринга',
  },
  {
    username: 'offline',
    client_name: 'ООО «Офлайн Тест»',
    client_type: 'OOO',
    client_id: 'c-7',
    outcome: 'approved',
    unavailableOnce: true, // первая отправка вернёт 503, чтобы проверить экран «Повторить»
    title: 'Проверка ошибки 503: первая отправка не проходит',
  },
  {
    username: 'manager',
    role: 'bank',
    title: 'Сотрудник банка: очередь заявок и ручной разбор',
  },
];

const DEMO_PASSWORD = 'demo';
const OUTCOMES = ['approved', 'counter_offer', 'info_requested', 'rejected'];

// Этапы после отправки: через сколько миллисекунд наступает каждый.
// Путь зависит от исхода, как в статусной модели:
// стоп-фактор и расхождение выручки обнаруживаются на обогащении, до скоринга.
function submitTimeline(outcome) {
  const start = [
    { at: 0, stage: 'submitted' },
    { at: 1500, stage: 'checking' },
    { at: 3500, stage: 'enrichment' },
  ];
  if (outcome === 'stop_factor' || outcome === 'info_requested') {
    return [...start, { at: 6000, stage: 'decision' }];
  }
  const scored = [...start, { at: 6000, stage: 'scoring' }, { at: 8000, stage: 'scored' }, { at: 10000, stage: 'decision' }];
  // При manual_review заявка после скоринга ждёт решения сотрудника банка (bankDecide).
  return scored;
}

// После ответа на дозапрос заявка оценивается заново, чуть быстрее.
const INFO_TIMELINE = [
  { at: 0, stage: 'info_received' },
  { at: 2000, stage: 'scoring' },
  { at: 4000, stage: 'scored' },
  { at: 6000, stage: 'decision' },
];

const PRODUCTS = [
  {
    id: 'p-working-capital',
    name: 'Кредит на пополнение оборотных средств',
    description: 'Для закупки товара и текущих расходов',
    min_amount: '300000.00',
    max_amount: '10000000.00',
    min_term_months: 3,
    max_term_months: 36,
    rate_from: 17.5,
    purposes: ['Закупка товара', 'Зарплата сотрудникам', 'Аренда'],
    requires_collateral: false,
  },
  {
    id: 'p-express',
    name: 'Экспресс-кредит без залога',
    description: 'Небольшая сумма с быстрым решением',
    min_amount: '100000.00',
    max_amount: '3000000.00',
    min_term_months: 3,
    max_term_months: 24,
    rate_from: 21.9,
    purposes: ['Закупка товара', 'Ремонт помещения', 'Маркетинг', 'Другое'],
    requires_collateral: false,
  },
  {
    id: 'p-investment',
    name: 'Кредит на развитие бизнеса',
    description: 'Покупка оборудования, открытие новой точки',
    min_amount: '1000000.00',
    max_amount: '30000000.00',
    min_term_months: 12,
    max_term_months: 60,
    rate_from: 16.9,
    purposes: ['Покупка оборудования', 'Открытие новой точки', 'Покупка транспорта'],
    requires_collateral: true,
  },
];

// --- Хранилище ---

const STORAGE_KEY = 'alfa-mock-applications';

let session = null; // { token, account }
let unauthorizedHandler = null;
let applications = loadApplications();
let nextId = applications.reduce((max, a) => Math.max(max, Number(a.id.split('-')[1]) || 0), 0) + 1;
const unavailableShown = new Set(); // client_id, кому уже показали 503

function loadApplications() {
  try {
    return JSON.parse(localStorage.getItem(STORAGE_KEY)) || [];
  } catch {
    return [];
  }
}

// Перечитывает заявки из localStorage: их могла изменить вкладка сотрудника или клиента.
function syncApplications() {
  applications = loadApplications();
  nextId = Math.max(nextId, applications.reduce((max, a) => Math.max(max, Number(a.id.split('-')[1]) || 0), 0) + 1);
}

function saveApplications() {
  try {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(applications));
  } catch {
    // localStorage недоступен (приватный режим): работаем только в памяти
  }
}

// Сбросить все заявки мока, например кнопкой на демо.
export function resetMock() {
  applications = [];
  nextId = 1;
  unavailableShown.clear();
  saveApplications();
}

// --- Вспомогательное ---

function delay() {
  return new Promise((resolve) => setTimeout(resolve, 250 + Math.random() * 350));
}

function copy(value) {
  return JSON.parse(JSON.stringify(value));
}

function nowIso(ms = Date.now()) {
  return new Date(ms).toISOString();
}

function fail(status, message, data = null) {
  throw new ApiError(status, message || ERROR_MESSAGES[status], data);
}

// Ошибка 422 в формате FastAPI, его же разбирает fieldErrors() из errors.js.
function failValidation(errors) {
  fail(422, ERROR_MESSAGES[422], {
    detail: Object.entries(errors).map(([field, msg]) => ({ loc: ['body', field], msg, type: 'value_error' })),
  });
}

function requireAuth() {
  if (!session) {
    unauthorizedHandler?.();
    fail(401);
  }
  return session.account;
}

function requireBank() {
  const account = requireAuth();
  if (account.role !== 'bank') fail(403, 'Доступно только сотрудникам банка');
  return account;
}

// Исход для client_id. Для демо-аккаунтов он задан, для остальных выбирается по хешу,
// поэтому один и тот же клиент всегда получает один и тот же исход.
function outcomeFor(account) {
  if (account.outcome) return account.outcome;
  let hash = 0;
  for (const ch of account.client_id) hash = (hash * 31 + ch.charCodeAt(0)) >>> 0;
  return OUTCOMES[hash % OUTCOMES.length];
}

function findOwnApplication(id) {
  const account = requireAuth();
  syncApplications();
  const app = applications.find((a) => a.id === id && a.client_id === account.client_id);
  if (!app) fail(404);
  return app;
}

function toAmount(number) {
  return number.toFixed(2);
}

function monthlyPayment(amount, ratePercent, months) {
  const r = ratePercent / 100 / 12;
  return (amount * r) / (1 - Math.pow(1 + r, -months));
}

// Убирает служебные поля перед отдачей наружу.
// Поля с подчёркиванием (таймер, исход, внутренний комментарий сотрудника) клиенту не отдаются.
function publicView(app) {
  return copy(Object.fromEntries(Object.entries(app).filter(([key]) => !key.startsWith('_'))));
}

// --- Проверка полей заявки ---

const AMOUNT_RE = /^\d+(\.\d{1,2})?$/;

function validate(fields) {
  const errors = {};
  const product = PRODUCTS.find((p) => p.id === fields.product_id);

  if (!/^(\d{10}|\d{12})$/.test(String(fields.inn ?? ''))) {
    errors.inn = 'ИНН состоит из 10 цифр для ООО или 12 цифр для ИП';
  }
  if (!product) {
    errors.product_id = 'Выберите продукт';
  }
  if (typeof fields.amount !== 'string' || !AMOUNT_RE.test(fields.amount)) {
    errors.amount = 'Сумма указывается строкой, не больше двух знаков после точки';
  } else if (product) {
    const amount = Number(fields.amount);
    if (amount < Number(product.min_amount) || amount > Number(product.max_amount)) {
      errors.amount = `Сумма от ${Number(product.min_amount).toLocaleString('ru-RU')} до ${Number(product.max_amount).toLocaleString('ru-RU')} ₽`;
    }
  }
  if (!Number.isInteger(fields.term_months)) {
    errors.term_months = 'Укажите срок в месяцах';
  } else if (product && (fields.term_months < product.min_term_months || fields.term_months > product.max_term_months)) {
    errors.term_months = `Срок от ${product.min_term_months} до ${product.max_term_months} месяцев`;
  }
  if (!fields.purpose || !String(fields.purpose).trim()) {
    errors.purpose = 'Укажите цель кредита';
  }
  if (Object.keys(errors).length) failValidation(errors);
}

// --- Скоринг и решение ---

const SCORING = {
  approved: { score: 780, pd: 0.03, grade: 'A', reasons: ['Стабильная выручка', 'Нет просрочек в БКИ'] },
  counter_offer: { score: 640, pd: 0.08, grade: 'B', reasons: ['Запрошенная сумма выше 1,5 месячной выручки'] },
  info_requested: { score: 590, pd: 0.12, grade: 'C', reasons: ['Недостаточно данных о выручке'] },
  rejected: { score: 410, pd: 0.31, grade: 'F', reasons: ['Срок работы меньше 6 месяцев', 'Просрочки в БКИ'] },
  manual_review: { score: 610, pd: 0.1, grade: 'D', reasons: ['Тонкая кредитная история', 'Пограничный риск'] },
};

function buildScoring(outcome) {
  return { ...SCORING[outcome], model_version: 'mock-1.0' };
}

function buildDecision(app, outcome) {
  const product = PRODUCTS.find((p) => p.id === app.product_id);
  const requested = Number(app.amount);

  if (outcome === 'approved') {
    const rate = product.rate_from + 1;
    return {
      outcome,
      approved_amount: toAmount(requested),
      term_months: app.term_months,
      rate,
      monthly_payment: toAmount(monthlyPayment(requested, rate, app.term_months)),
      product_id: product.id,
      reasons: ['У вашего бизнеса стабильная выручка', 'В кредитной истории нет просрочек'],
      next_steps: 'Примите предложение, чтобы перейти к подписанию',
    };
  }

  if (outcome === 'counter_offer') {
    const amount = Math.max(Number(product.min_amount), Math.floor((requested * 0.6) / 50000) * 50000);
    const term = Math.min(product.max_term_months, app.term_months + 6);
    const rate = product.rate_from + 2;
    return {
      outcome,
      approved_amount: toAmount(amount),
      term_months: term,
      rate,
      monthly_payment: toAmount(monthlyPayment(amount, rate, term)),
      product_id: product.id,
      reasons: [
        'Запрошенная сумма выше полуторной месячной выручки',
        'Хорошая платёжная история, поэтому предлагаем больший срок',
      ],
      next_steps: 'Примите предложение, чтобы перейти к подписанию, или откажитесь от него',
    };
  }

  if (outcome === 'info_requested') {
    return {
      outcome,
      approved_amount: null,
      term_months: null,
      rate: null,
      monthly_payment: null,
      product_id: product.id,
      reasons: ['Нам не хватает данных о выручке, чтобы принять решение'],
      next_steps: 'Заполните недостающие данные, и мы пересмотрим заявку за пару минут',
    };
  }

  if (outcome === 'stop_factor') {
    return {
      outcome: 'rejected',
      approved_amount: null,
      term_months: null,
      rate: null,
      monthly_payment: null,
      product_id: product.id,
      reasons: ['По данным ЕГРЮЛ компания находится в процессе ликвидации, поэтому банк не может выдать кредит'],
      next_steps: 'Если данные в ЕГРЮЛ устарели, обратитесь в отделение банка с выпиской',
    };
  }

  return {
    outcome: 'rejected',
    approved_amount: null,
    term_months: null,
    rate: null,
    monthly_payment: null,
    product_id: product.id,
    reasons: [
      'Бизнес работает меньше 6 месяцев, а для этого продукта нужно не меньше полугода',
      'В кредитной истории есть просрочки за последний год',
    ],
    next_steps: 'Вы можете подать заявку повторно через 3 месяца. Погашение текущих просрочек повысит шансы',
  };
}

const INFO_REQUEST = {
  message: 'Уточните среднюю месячную выручку за последние 6 месяцев',
  fields: [{ key: 'monthly_revenue', label: 'Средняя выручка в месяц, ₽', type: 'number', required: true }],
};

// --- Движение по этапам ---

function startTimeline(app, timeline, outcome) {
  app._timeline = timeline;
  app._timelineStart = Date.now();
  app._outcome = outcome;
  app.status = 'submitted';
  app.next_action = 'none';
  app.decision = null;
  app.info_request = null;
  advance(app);
}

// Записывает исход решения в заявку.
function applyDecision(app, outcome, at, comment = STAGES.decision) {
  const status = outcome === 'stop_factor' ? 'rejected' : outcome;
  app.status = status;
  app.decision = buildDecision(app, outcome);
  if (status === 'info_requested') {
    app.info_request = copy(INFO_REQUEST);
    app.next_action = 'provide_info';
  } else if (status === 'rejected') {
    app.next_action = 'none';
  } else {
    app.next_action = 'accept_or_decline';
  }
  addHistory(app, status, at, comment);
}

function addHistory(app, status, atMs, comment = STAGES[status]) {
  app.history.push({ status, at: nowIso(atMs), comment });
  app.updated_at = nowIso(atMs);
}

// Применяет все этапы, время которых уже наступило.
function advance(app) {
  if (!app._timeline) return;
  const elapsed = Date.now() - app._timelineStart;

  while (app._timeline.length && app._timeline[0].at <= elapsed) {
    const step = app._timeline.shift();
    const at = app._timelineStart + step.at;

    if (step.stage === 'scored') {
      app.status = 'scored';
      app.scoring = buildScoring(app._outcome === 'stop_factor' ? 'rejected' : app._outcome);
      addHistory(app, 'scored', at);
    } else if (step.stage === 'decision') {
      const outcome = app._outcome;
      if (outcome === 'stop_factor') addHistory(app, 'stop_factor', at);
      if (outcome === 'info_requested' && !app.scoring) addHistory(app, 'revenue_mismatch', at);
      if (outcome === 'manual_review') {
        app.status = 'manual_review';
        app.next_action = 'none';
        addHistory(app, 'manual_review', at);
      } else {
        applyDecision(app, outcome, at);
      }
    } else {
      // submitted, checking, enrichment, scoring, info_received: заявка в обработке
      app.status = step.stage === 'info_received' ? 'submitted' : step.stage;
      addHistory(app, step.stage, at);
    }
  }

  if (!app._timeline.length) {
    delete app._timeline;
    delete app._timelineStart;
  }
}

function advanceAll() {
  let changed = false;
  for (const app of applications) {
    if (app._timeline) {
      advance(app);
      changed = true;
    }
  }
  if (changed) saveApplications();
}

// --- Функции API (те же имена, что в client.js) ---

export function onUnauthorized(handler) {
  unauthorizedHandler = handler;
}

export function isLoggedIn() {
  return session !== null;
}

export function logout() {
  session = null;
}

export async function login(username, password) {
  await delay();
  const name = String(username ?? '').trim().toLowerCase();
  if (!name || password !== DEMO_PASSWORD) {
    fail(401, 'Неверный логин или пароль. В демо-режиме пароль: demo');
  }
  // Незнакомый логин тоже пускаем, исход для него выбирается по client_id.
  const account = DEMO_ACCOUNTS.find((a) => a.username === name) || { username: name, client_id: `c-${name}` };
  const role = account.role || 'client';
  session = { token: `mock-token-${account.client_id || account.username}-${Date.now()}`, account: { ...account, role } };
  return { access_token: session.token, token_type: 'bearer', role };
}

export async function getProducts() {
  await delay();
  requireAuth();
  return copy(PRODUCTS);
}

export async function createApplication(data) {
  await delay();
  const account = requireAuth();
  const fields = {
    inn: data?.inn,
    product_id: data?.product_id,
    amount: data?.amount,
    term_months: data?.term_months,
    purpose: data?.purpose,
  };
  validate(fields);
  syncApplications();

  const now = Date.now();
  const app = {
    id: `app-${nextId++}`,
    client_id: account.client_id,
    client_name: account.client_name || `Клиент ${account.username}`,
    client_type: account.client_type || (String(fields.inn).length === 12 ? 'IP' : 'OOO'),
    ...fields,
    status: 'draft',
    next_action: 'submit',
    created_at: nowIso(now),
    updated_at: nowIso(now),
    history: [],
    scoring: null,
    decision: null,
    info_request: null,
  };
  addHistory(app, 'draft', now);
  applications.push(app);
  saveApplications();
  return publicView(app);
}

export async function listApplications({ limit = 20, offset = 0 } = {}) {
  await delay();
  const account = requireAuth();
  syncApplications();
  if (!Number.isInteger(limit) || limit < 1 || limit > 100) failValidation({ limit: 'limit от 1 до 100' });
  if (!Number.isInteger(offset) || offset < 0) failValidation({ offset: 'offset не меньше 0' });
  advanceAll();
  return applications
    .filter((a) => a.client_id === account.client_id)
    .sort((a, b) => b.created_at.localeCompare(a.created_at))
    .slice(offset, offset + limit)
    .map(publicView);
}

export async function getApplication(id) {
  await delay();
  const app = findOwnApplication(id);
  advance(app);
  saveApplications();
  return publicView(app);
}

export async function updateApplication(id, changes) {
  await delay();
  const app = findOwnApplication(id);
  if (app.status !== 'draft') fail(409);

  const allowed = ['inn', 'product_id', 'amount', 'term_months', 'purpose'];
  const errors = {};
  for (const [key, value] of Object.entries(changes ?? {})) {
    if (!allowed.includes(key)) errors[key] = 'Это поле нельзя изменить';
    else if (value === null) errors[key] = 'Значение не может быть пустым';
  }
  if (Object.keys(errors).length) failValidation(errors);

  const merged = { ...app, ...changes };
  validate(merged);
  Object.assign(app, changes, { updated_at: nowIso() });
  saveApplications();
  return publicView(app);
}

export async function submitApplication(id) {
  await delay();
  const app = findOwnApplication(id);
  const account = session.account;

  // Повторная отправка возвращает текущее состояние, как на бэке.
  if (app.status !== 'draft') {
    advance(app);
    return publicView(app);
  }

  if (account.unavailableOnce && !unavailableShown.has(account.client_id)) {
    unavailableShown.add(account.client_id);
    app.next_action = 'retry';
    saveApplications();
    fail(503);
  }

  startTimeline(app, submitTimeline(outcomeFor(account)), outcomeFor(account));
  saveApplications();
  return publicView(app);
}

export async function sendInfo(id, answers) {
  await delay();
  const app = findOwnApplication(id);
  if (app.status !== 'info_requested') fail(409);

  const errors = {};
  for (const field of (app.info_request || INFO_REQUEST).fields) {
    const value = answers?.[field.key];
    if (field.required && (value === undefined || value === null || String(value).trim() === '')) {
      errors[field.key] = 'Обязательное поле';
    } else if (field.type === 'number' && value != null && String(value).trim() !== '' && !(Number(value) > 0)) {
      errors[field.key] = 'Введите число больше нуля';
    }
  }
  if (Object.keys(errors).length) failValidation(errors);

  app.info_answers = copy(answers);
  // После дозапроса банк получает данные и одобряет заявку.
  // Если дозапрос назначил сотрудник, заявка возвращается к нему на ручной разбор.
  startTimeline(app, copy(INFO_TIMELINE), app._outcome === 'manual_review' ? 'manual_review' : 'approved');
  saveApplications();
  return publicView(app);
}

export async function acceptOffer(id) {
  await delay();
  const app = findOwnApplication(id);
  advance(app);
  if (app.status !== 'approved' && app.status !== 'counter_offer') fail(409);
  app.status = 'signing';
  app.next_action = 'sign';
  addHistory(app, 'signing', Date.now());
  saveApplications();
  return publicView(app);
}

export async function declineOffer(id) {
  await delay();
  const app = findOwnApplication(id);
  advance(app);
  if (app.status !== 'approved' && app.status !== 'counter_offer') fail(409);
  app.status = 'cancelled';
  app.next_action = 'none';
  addHistory(app, 'cancelled', Date.now());
  saveApplications();
  return publicView(app);
}

// Подписание имитируется: подходит любой код из 4 цифр.
export async function signApplication(id, code) {
  await delay();
  const app = findOwnApplication(id);
  if (app.status !== 'signing') fail(409);
  if (!/^\d{4}$/.test(String(code ?? ''))) failValidation({ code: 'Код состоит из 4 цифр' });
  app.status = 'issued';
  app.next_action = 'none';
  addHistory(app, 'issued', Date.now());
  saveApplications();
  return publicView(app);
}

// --- Кабинет сотрудника банка (часть 2.7 контракта) ---

// Данные обогащения по исходу: так в карточке видно, откуда взялось решение.
const ENRICHMENT = {
  approved: {
    egrul: { status: 'active', registered_at: '2019-03-14', okved: '49.41 Грузовые перевозки', region: 'Москва', liquidation: false },
    fns: { revenue_last_year: '48000000.00', tax_debt: '0.00', employees: 23 },
    bki: { active_loans: 1, overdue_days_max: 0, requests_30d: 1 },
  },
  counter_offer: {
    egrul: { status: 'active', registered_at: '2021-08-02', okved: '47.11 Розничная торговля', region: 'Казань', liquidation: false },
    fns: { revenue_last_year: '7200000.00', tax_debt: '0.00', employees: 6 },
    bki: { active_loans: 2, overdue_days_max: 0, requests_30d: 3 },
  },
  info_requested: {
    egrul: { status: 'active', registered_at: '2022-05-20', okved: '43.39 Отделочные работы', region: 'Тверь', liquidation: false },
    fns: { revenue_last_year: '3100000.00', tax_debt: '0.00', employees: 3 },
    bki: { active_loans: 0, overdue_days_max: 0, requests_30d: 1 },
  },
  rejected: {
    egrul: { status: 'active', registered_at: '2026-06-10', okved: '62.01 Разработка ПО', region: 'Самара', liquidation: false },
    fns: { revenue_last_year: '450000.00', tax_debt: '38000.00', employees: 1 },
    bki: { active_loans: 3, overdue_days_max: 64, requests_30d: 7 },
  },
  manual_review: {
    egrul: { status: 'active', registered_at: '2023-04-12', okved: '56.10 Деятельность ресторанов', region: 'Москва', liquidation: false },
    fns: { revenue_last_year: '9600000.00', tax_debt: '0.00', employees: 4 },
    bki: { active_loans: 0, overdue_days_max: 0, requests_30d: 2 },
  },
  stop_factor: {
    egrul: { status: 'liquidating', registered_at: '2015-11-03', okved: '46.90 Оптовая торговля', region: 'Пермь', liquidation: true },
    fns: { revenue_last_year: '1200000.00', tax_debt: '410000.00', employees: 2 },
    bki: { active_loans: 2, overdue_days_max: 120, requests_30d: 0 },
  },
};

function bankView(app) {
  const view = publicView(app);
  view.client = { name: app.client_name, inn: app.inn, type: app.client_type };
  // Обогащение появляется, когда заявка прошла этап enrichment.
  const enriched = app.history.some((h) => h.status === 'enrichment');
  view.enrichment = enriched ? copy(ENRICHMENT[app._outcome] || ENRICHMENT.approved) : null;
  view.bank_comment = app._bank_comment ?? null;
  return view;
}

function findAnyApplication(id) {
  const app = applications.find((a) => a.id === id);
  if (!app) fail(404);
  return app;
}

// Очередь всех заявок. status: строка вида 'manual_review' или 'manual_review,scored'.
export async function bankListApplications({ status, limit = 50, offset = 0 } = {}) {
  await delay();
  requireBank();
  syncApplications();
  advanceAll();
  const statuses = status ? String(status).split(',') : null;
  return applications
    .filter((a) => a.status !== 'draft')
    .filter((a) => !statuses || statuses.includes(a.status))
    .sort((a, b) => b.created_at.localeCompare(a.created_at))
    .slice(offset, offset + limit)
    .map((a) => ({
      id: a.id,
      client_name: a.client_name,
      inn: a.inn,
      product_id: a.product_id,
      amount: a.amount,
      term_months: a.term_months,
      status: a.status,
      grade: a.scoring?.grade ?? null,
      created_at: a.created_at,
      updated_at: a.updated_at,
    }));
}

export async function bankGetApplication(id) {
  await delay();
  requireBank();
  syncApplications();
  const app = findAnyApplication(id);
  advance(app);
  saveApplications();
  return bankView(app);
}

// Решение сотрудника по заявке на ручном разборе.
export async function bankDecide(id, body) {
  await delay();
  requireBank();
  syncApplications();
  const app = findAnyApplication(id);
  advance(app);
  if (app.status !== 'manual_review') fail(409, 'Решение можно принять только по заявке на ручном разборе');

  const outcome = body?.outcome;
  const errors = {};
  if (!['approved', 'counter_offer', 'info_requested', 'rejected'].includes(outcome)) errors.outcome = 'Выберите решение';
  const reasons = (body?.reasons || []).map((r) => String(r).trim()).filter(Boolean);
  if (!reasons.length) errors.reasons = 'Объясните клиенту причину решения';

  const product = PRODUCTS.find((p) => p.id === app.product_id);
  let amount = null;
  let term = null;
  let rate = null;
  if (outcome === 'approved' || outcome === 'counter_offer') {
    amount = Number(body.approved_amount);
    term = Number(body.term_months);
    rate = Number(body.rate);
    if (!(amount > 0)) errors.approved_amount = 'Укажите сумму';
    else if (product && (amount < Number(product.min_amount) || amount > Number(product.max_amount))) {
      errors.approved_amount = `Сумма от ${Number(product.min_amount).toLocaleString('ru-RU')} до ${Number(product.max_amount).toLocaleString('ru-RU')} ₽`;
    }
    if (!Number.isInteger(term) || term < 1) errors.term_months = 'Укажите срок в месяцах';
    if (!(rate > 0 && rate < 100)) errors.rate = 'Укажите ставку';
  }
  if (outcome === 'info_requested' && !body?.info_request?.fields?.length) {
    errors.info_request = 'Укажите, какие данные запросить';
  }
  if (Object.keys(errors).length) failValidation(errors);

  const now = Date.now();
  app._bank_comment = body.comment ? String(body.comment) : null;
  // После ответа на дозапрос, назначенный сотрудником, заявка снова идёт на ручной разбор.
  if (outcome === 'info_requested') app._outcome = 'manual_review';
  app.status = outcome;
  app.decision = {
    outcome,
    approved_amount: amount != null ? toAmount(amount) : null,
    term_months: term,
    rate,
    monthly_payment: amount != null ? toAmount(monthlyPayment(amount, rate, term)) : null,
    product_id: app.product_id,
    reasons,
    next_steps: body.next_steps || DEFAULT_NEXT_STEPS[outcome],
  };
  app.info_request = outcome === 'info_requested' ? copy(body.info_request) : null;
  app.next_action = { approved: 'accept_or_decline', counter_offer: 'accept_or_decline', info_requested: 'provide_info', rejected: 'none' }[outcome];
  addHistory(app, outcome, now, 'Решение принял кредитный специалист');
  saveApplications();
  return bankView(app);
}

const DEFAULT_NEXT_STEPS = {
  approved: 'Примите предложение, чтобы перейти к подписанию',
  counter_offer: 'Примите предложение, чтобы перейти к подписанию, или откажитесь от него',
  info_requested: 'Заполните недостающие данные, и мы пересмотрим заявку',
  rejected: 'Вы можете подать новую заявку позже или выбрать другой продукт',
};
