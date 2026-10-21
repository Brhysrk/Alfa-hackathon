// Единая точка работы с API. Страницы импортируют функции только отсюда
// и никогда не вызывают fetch сами.
//
// VITE_USE_MOCKS=true  -> все функции берутся из mock.js (бэкенд не нужен)
// VITE_USE_MOCKS=false -> запросы идут на VITE_API_URL (по умолчанию http://localhost:8000)
import * as mock from './mock.js';
import { ApiError, ERROR_MESSAGES } from './errors.js';

export { ApiError, fieldErrors } from './errors.js';

export const USE_MOCKS = import.meta.env.VITE_USE_MOCKS === 'true';
const API_URL = (import.meta.env.VITE_API_URL || 'http://localhost:8000').replace(/\/$/, '');

// Токен хранится только в памяти (так требует контракт), после перезагрузки страницы нужно войти заново.
let accessToken = null;
let role = null; // 'client' или 'bank', приходит при входе
let unauthorizedHandler = null;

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
  if (USE_MOCKS) return mock.logout();
  accessToken = null;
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
      unauthorizedHandler?.();
    }
    const serverMessage = typeof data?.detail === 'string' ? data.detail : null;
    const message = serverMessage || ERROR_MESSAGES[response.status] || `Ошибка ${response.status}`;
    throw new ApiError(response.status, message, data);
  }
  return data;
}

// --- Авторизация ---

// Возвращает { access_token, role }. Токен и роль сохраняются сами, отдельно их хранить не нужно.
// Если бэк пока не присылает role, считаем пользователя клиентом.
export async function login(username, password) {
  const data = USE_MOCKS
    ? await mock.login(username, password)
    : await request('POST', '/auth/login', { username, password });
  if (!USE_MOCKS) accessToken = data.access_token;
  role = data.role || 'client';
  return data;
}

// --- Продукты ---

// [{ id, name, ... }]. Пока бэк отдаёт только id и name, остальные поля (часть 2.3) есть в моке.
export function getProducts() {
  if (USE_MOCKS) return mock.getProducts();
  return request('GET', '/products');
}

// --- Заявки ---

// data: { inn, product_id, amount, term_months, purpose }. amount строкой: "1500000.00".
export function createApplication(data) {
  if (USE_MOCKS) return mock.createApplication(data);
  return request('POST', '/applications', data);
}

export function listApplications({ limit = 20, offset = 0 } = {}) {
  if (USE_MOCKS) return mock.listApplications({ limit, offset });
  return request('GET', `/applications?limit=${limit}&offset=${offset}`);
}

export function getApplication(id) {
  if (USE_MOCKS) return mock.getApplication(id);
  return request('GET', `/applications/${encodeURIComponent(id)}`);
}

// Передаются только изменяемые поля, null запрещён.
export function updateApplication(id, changes) {
  if (USE_MOCKS) return mock.updateApplication(id, changes);
  return request('PATCH', `/applications/${encodeURIComponent(id)}`, changes);
}

export function submitApplication(id) {
  if (USE_MOCKS) return mock.submitApplication(id);
  return request('POST', `/applications/${encodeURIComponent(id)}/submit`);
}

// --- Действия после решения (часть 2.2 контракта, на бэке пока нет) ---

// answers: ответы по ключам из info_request.fields, например { monthly_revenue: "950000" }.
export function sendInfo(id, answers) {
  if (USE_MOCKS) return mock.sendInfo(id, answers);
  return request('POST', `/applications/${encodeURIComponent(id)}/info`, answers);
}

export function acceptOffer(id) {
  if (USE_MOCKS) return mock.acceptOffer(id);
  return request('POST', `/applications/${encodeURIComponent(id)}/accept`);
}

export function declineOffer(id) {
  if (USE_MOCKS) return mock.declineOffer(id);
  return request('POST', `/applications/${encodeURIComponent(id)}/decline`);
}

export function signApplication(id, code) {
  if (USE_MOCKS) return mock.signApplication(id, code);
  return request('POST', `/applications/${encodeURIComponent(id)}/sign`, { code });
}

// --- Кабинет сотрудника банка (часть 2.7 контракта, на бэке пока нет) ---

// Очередь заявок. status: например 'manual_review' или 'manual_review,scored'.
export function bankListApplications({ status, limit = 50, offset = 0 } = {}) {
  if (USE_MOCKS) return mock.bankListApplications({ status, limit, offset });
  const query = new URLSearchParams({ limit, offset });
  if (status) query.set('status', status);
  return request('GET', `/bank/applications?${query}`);
}

// Карточка заявки: всё из getApplication плюс client и enrichment.
export function bankGetApplication(id) {
  if (USE_MOCKS) return mock.bankGetApplication(id);
  return request('GET', `/bank/applications/${encodeURIComponent(id)}`);
}

// body: { outcome, approved_amount, term_months, rate, reasons, next_steps, info_request, comment }.
export function bankDecide(id, body) {
  if (USE_MOCKS) return mock.bankDecide(id, body);
  return request('POST', `/bank/applications/${encodeURIComponent(id)}/decision`, body);
}
