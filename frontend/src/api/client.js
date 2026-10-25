// Единая точка работы с API v0.5. Страницы импортируют функции только отсюда
// и никогда не вызывают fetch сами.
//
// VITE_USE_MOCKS=true  -> все функции берутся из mock.js (бэкенд не нужен)
// VITE_USE_MOCKS=false -> запросы идут на VITE_API_URL (по умолчанию http://localhost:8000, в Docker /api)
//
// Ответы мока и бэка одинаковые по форме, поэтому экраны работают с полями контракта напрямую:
// events, scoring, decision, next_action, info_request, signing_code.
import * as mock from './mock.js';
import { ApiError, ERROR_MESSAGES, errorMessage } from './errors.js';

export { ApiError, fieldErrors } from './errors.js';

export const USE_MOCKS = import.meta.env.VITE_USE_MOCKS === 'true';
const API_URL = (import.meta.env.VITE_API_URL || 'http://localhost:8000').replace(/\/$/, '');

// Токен лежит в sessionStorage вкладки: обновление страницы (F5) не выбрасывает на экран входа,
// а закрытие вкладки завершает сессию. Токен живёт час, при 401 сессия сбрасывается.
// В банке вместо этого был бы httpOnly-cookie, недоступный скриптам страницы.
const SESSION_KEY = 'alfa-session';
let accessToken = null;
let role = null; // 'client' или 'bank', приходит при входе
let currentUser = null; // логин, под которым вошли
let unauthorizedHandler = null;

function storeSession() {
  try {
    if (accessToken || (USE_MOCKS && currentUser)) {
      sessionStorage.setItem(SESSION_KEY, JSON.stringify({ token: accessToken, role, user: currentUser }));
    } else {
      sessionStorage.removeItem(SESSION_KEY);
    }
  } catch {
    // sessionStorage недоступен: сессия живёт до перезагрузки страницы
  }
}

try {
  const saved = JSON.parse(sessionStorage.getItem(SESSION_KEY));
  if (saved && (saved.token || USE_MOCKS)) {
    accessToken = saved.token ?? null;
    role = saved.role ?? null;
    currentUser = saved.user ?? null;
    if (USE_MOCKS) mock.restore(currentUser, role);
  }
} catch {
  // нет сохранённой сессии
}

// --- Продукты ---

// Старые id продуктов бэк принимает как алиасы, но хранит канонические OBOR, INV, OVD, EXP.
const PRODUCT_CANON = {
  'p-working-capital': 'OBOR',
  working_capital: 'OBOR',
  'p-investment': 'INV',
  investment: 'INV',
  'p-overdraft': 'OVD',
  overdraft: 'OVD',
  'p-express': 'EXP',
  express: 'EXP',
};
export function canonicalProductId(id) {
  return PRODUCT_CANON[id] || id;
}
export function sameProduct(a, b) {
  return a != null && b != null && canonicalProductId(a) === canonicalProductId(b);
}

// Каталог на бэке содержит лимиты и ставки, но не описания и типовые цели. Их держим здесь.
const PRODUCT_INFO = {
  OBOR: {
    description: 'Для закупки товара, сырья и текущих расходов',
    purposes: ['Закупка товара', 'Зарплата сотрудникам', 'Пополнение оборотных средств', 'Сезонный запас'],
  },
  INV: {
    description: 'Для покупки оборудования, ремонта и расширения бизнеса',
    purposes: ['Покупка оборудования', 'Открытие новой точки', 'Ремонт и обновление помещения', 'Транспорт и спецтехника'],
  },
  OVD: {
    // Учебное упрощение: это обычный кредит на 12 месяцев (одна сумма, равные платежи), а не возобновляемый лимит.
    description: 'Разовая сумма на 12 месяцев на оборотные средства и кассовые разрывы, погашение равными платежами',
    purposes: ['Кассовый разрыв', 'Зарплата сотрудникам', 'Пополнение оборотных средств'],
  },
  EXP: {
    description: 'Небольшая сумма на короткий срок без залога',
    purposes: ['Срочные расходы', 'Закупка товара', 'Реклама и маркетинг'],
  },
};

// Порядок карточек на экране: сначала самые частые продукты.
const PRODUCT_ORDER = ['OBOR', 'INV', 'EXP', 'OVD'];

// collateral приходит текстом: «нет» или «по решению».
function normalizeProduct(product) {
  const info = PRODUCT_INFO[canonicalProductId(product.id)] || {};
  return {
    ...product,
    ...info,
    requires_collateral: product.collateral === 'нет' ? false : null,
    // Ставка, по которой банк считает предложение: середина диапазона продукта.
    base_rate:
      product.rate_from != null && product.rate_to != null
        ? (Number(product.rate_from) + Number(product.rate_to)) / 2
        : product.rate_from,
  };
}

// --- Запросы ---

// Вызывается при любом ответе 401. В App.jsx сюда передаётся переход на экран входа.
export function onUnauthorized(handler) {
  unauthorizedHandler = handler;
  if (USE_MOCKS) mock.onUnauthorized(handler);
}

export function isLoggedIn() {
  return USE_MOCKS ? mock.isLoggedIn() : accessToken !== null;
}

export function logout() {
  role = null;
  currentUser = null;
  accessToken = null;
  storeSession();
  if (USE_MOCKS) mock.logout();
}

// Логин текущего пользователя.
export function getUser() {
  return currentUser;
}

// Роль после входа: 'client' или 'bank'. По ней App.jsx выбирает кабинет.
export function getRole() {
  return role;
}

async function request(method, path, body) {
  const headers = { Accept: 'application/json' };
  if (body !== undefined) headers['Content-Type'] = 'application/json';
  if (accessToken) headers.Authorization = `Bearer ${accessToken}`;

  let response;
  try {
    response = await fetch(API_URL + path, {
      method,
      headers,
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch {
    throw new ApiError(0, ERROR_MESSAGES[0]);
  }

  const text = await response.text();
  let data = null;
  if (text) {
    try {
      data = JSON.parse(text);
    } catch {
      data = text;
    }
  }

  if (!response.ok) {
    if (response.status === 401) {
      accessToken = null;
      role = null;
      storeSession();
      unauthorizedHandler?.();
    }
    throw new ApiError(response.status, errorMessage(response.status, data), data);
  }
  return data;
}

// В режиме моков те же функции берутся из mock.js.
function call(name, ...args) {
  return mock[name](...args);
}

const enc = encodeURIComponent;

// --- Авторизация ---

// Возвращает { access_token, token_type, expires_in, role }. Токен и роль сохраняются сами.
export async function login(username, password) {
  const data = USE_MOCKS ? await call('login', username, password) : await request('POST', '/auth/login', { username, password });
  if (!USE_MOCKS) accessToken = data.access_token;
  currentUser = username;
  role = data.role || 'client';
  storeSession();
  return data;
}

// --- Справочники ---

// [{ id, name, min_amount, max_amount, min_term_months, max_term_months, rate_from, rate_to, ... }]
// плюс description, purposes, requires_collateral и base_rate, которые добавляет фронт.
export async function getProducts() {
  const list = USE_MOCKS ? await call('getProducts') : await request('GET', '/products');
  return list
    .map(normalizeProduct)
    .sort((a, b) => PRODUCT_ORDER.indexOf(canonicalProductId(a.id)) - PRODUCT_ORDER.indexOf(canonicalProductId(b.id)));
}

// Кто вошёл и от какой компании работает. Компания определяется входом, ИНН клиент не вводит:
// { login, role, company: { client_id, inn, name, legal_form, registered_at, okved_main, representative } | null,
//   last_request: { product_id, amount, term_months, purpose } | null, consents: { bki_request: { version, text } } }.
// Заодно проверяет токен после перезагрузки страницы: при 401 сработает onUnauthorized.
export async function getMe() {
  const me = USE_MOCKS ? await call('getMe') : await request('GET', '/me');
  role = me.role;
  currentUser = me.login;
  storeSession();
  return me;
}

// Предварительный лимит по оборотам счёта на каждый продукт, до заявки и без запроса в БКИ:
// [{ product_id, name, eligible, available_amount, reference_term_months, rate_from, reason, basis }].
export function getOffers() {
  return USE_MOCKS ? call('getOffers') : request('GET', '/me/offers');
}

// --- Заявки клиента ---

// data: { product_id, amount, term_months, purpose }. amount строкой: "1500000.00". Компания берётся из входа.
export function createApplication(data) {
  return USE_MOCKS ? call('createApplication', data) : request('POST', '/applications', data);
}

export function listApplications({ limit = 20, offset = 0 } = {}) {
  return USE_MOCKS ? call('listApplications', { limit, offset }) : request('GET', `/applications?limit=${limit}&offset=${offset}`);
}

export function getApplication(id) {
  return USE_MOCKS ? call('getApplication', id) : request('GET', `/applications/${enc(id)}`);
}

// Меняются только переданные поля и только у черновика.
export function updateApplication(id, changes) {
  return USE_MOCKS ? call('updateApplication', id, changes) : request('PATCH', `/applications/${enc(id)}`, changes);
}

// consent: согласие клиента на запрос кредитной истории, без него сервер вернёт 422.
// Обработка идёт в несколько этапов: ответ приходит сразу, ход заявки видно в steps и status.
export function submitApplication(id, { consent = false } = {}) {
  const body = { consent_bki: consent };
  return USE_MOCKS ? call('submitApplication', id, body) : request('POST', `/applications/${enc(id)}/submit`, body);
}

// Повтор проверки после сбоя источника данных (next_action === 'retry_check'). Уже полученные данные не запрашиваются.
// consent: нужен только заявке без сохранённого согласия (app.consent_required), например созданной до версии 0.5.
export function retryApplication(id, { consent = false } = {}) {
  const body = consent ? { consent_bki: true } : undefined;
  return USE_MOCKS ? call('retryApplication', id, body) : request('POST', `/applications/${enc(id)}/retry`, body);
}

// answers: ровно ключи из info_request.fields, например { has_bank_statement: true } или { declared_revenue: "3000000" }.
// consent: как у retryApplication, добавляется к ответу отдельным полем consent_bki.
export function sendInfo(id, answers, { consent = false } = {}) {
  const body = consent ? { ...answers, consent_bki: true } : answers;
  return USE_MOCKS ? call('sendInfo', id, body) : request('POST', `/applications/${enc(id)}/info`, body);
}

// Продолжение заявки, созданной до версии 0.5 (app.consent_required в статусах manual_review, approved, counter_offer):
// клиент даёт согласие, банк собирает данные заново и пересчитывает условия. Согласие задним числом не создаётся.
export function continueApplication(id, { consent = false } = {}) {
  const body = { consent_bki: consent };
  return USE_MOCKS ? call('continueApplication', id, body) : request('POST', `/applications/${enc(id)}/continue`, body);
}

export function acceptOffer(id) {
  return USE_MOCKS ? call('acceptOffer', id) : request('POST', `/applications/${enc(id)}/accept`);
}

export function declineOffer(id) {
  return USE_MOCKS ? call('declineOffer', id) : request('POST', `/applications/${enc(id)}/decline`);
}

// code: 4 цифры. В демо код приходит в signing_code, когда заявка в signing.
export function signApplication(id, code) {
  return USE_MOCKS ? call('signApplication', id, code) : request('POST', `/applications/${enc(id)}/sign`, { code });
}

// --- Кабинет сотрудника банка ---

// Очередь заявок всех клиентов, новые сверху. status: например 'manual_review' или 'manual_review,info_requested'.
// Ответ: [{ id, client_name, inn, product_id, amount, term_months, status, grade, created_at, updated_at }].
export function bankListApplications({ status, limit = 100, offset = 0 } = {}) {
  if (USE_MOCKS) return call('bankListApplications', { status, limit, offset });
  const query = new URLSearchParams({ limit, offset });
  if (status) query.set('status', status);
  return request('GET', `/bank/applications?${query}`);
}

// Карточка: поля клиентской заявки плюс updated_at, client, enrichment и приватный журнал reviews.
export function bankGetApplication(id) {
  return USE_MOCKS ? call('bankGetApplication', id) : request('GET', `/bank/applications/${enc(id)}`);
}

// body: { outcome, reasons, comment, next_steps?, approved_amount?, term_months?, rate?, info_request?, population_exception? }.
// Решение возможно только в manual_review, иначе 409. population_exception: основание для одобрения заявки вне популяции
// модели (массовый адрес); при ограничении по счёту одобрение невозможно, пока данные не обновлены (bankRefreshData).
export function bankDecide(id, body) {
  return USE_MOCKS ? call('bankDecide', id, body) : request('POST', `/bank/applications/${enc(id)}/decision`, body);
}

// Свежие данные источников и пересчёт заявки на ручном разборе, например после снятия ограничения по счёту.
export function bankRefreshData(id) {
  return USE_MOCKS ? call('bankRefreshData', id) : request('POST', `/bank/applications/${enc(id)}/refresh-data`);
}

// --- ИИ-ассистент по заявке ---

// messages: [{ role: 'user' | 'assistant', content }], последнее сообщение от клиента.
// Ответ: { answer, source: 'llm' | 'fallback' | 'guard', suggestions }.
export function askApplicationAssistant(id, messages) {
  return request('POST', `/applications/${enc(id)}/assistant`, { messages });
}
