// Общая ошибка API. Её бросают и client.js, и mock.js,
// поэтому страницы обрабатывают ошибки одинаково в обоих режимах.
export class ApiError extends Error {
  constructor(status, message, data = null) {
    super(message);
    this.name = 'ApiError';
    this.status = status; // HTTP-код: 401, 403, 404, 409, 422, 503...
    this.data = data; // тело ответа сервера, если оно было
  }
}

// Тексты по умолчанию для экрана, если сервер не прислал свой.
export const ERROR_MESSAGES = {
  0: 'Нет связи с сервером. Проверьте подключение и попробуйте ещё раз',
  401: 'Нужно войти заново',
  403: 'Недостаточно прав для этого действия',
  404: 'Заявка не найдена',
  409: 'Заявку уже нельзя изменить в этом статусе',
  422: 'Проверьте правильность заполнения полей',
  503: 'Оценка временно недоступна, ваш черновик сохранён',
};

// Бэк (FastAPI) отвечает на 422 двумя способами:
// - бизнес-ошибка строкой: { detail: 'Сумма вне условий продукта' };
// - ошибка схемы списком: { detail: [{ loc: ['body', 'amount'], msg: '...', type: '...' }] }.
// Текст для экрана: строку показываем как есть, список переводим на русский.
export function errorMessage(status, data) {
  const detail = data?.detail;
  if (typeof detail === 'string') return detail;
  if (Array.isArray(detail) && detail.length) {
    const fields = Object.keys(fieldErrors({ data }));
    const names = fields.map((f) => FIELD_NAMES[f]).filter(Boolean);
    return names.length ? `Проверьте поля: ${names.join(', ')}` : ERROR_MESSAGES[422];
  }
  return ERROR_MESSAGES[status] || `Ошибка ${status}`;
}

// Ошибки по полям из ответа 422 в виде { amount: 'текст', inn: 'текст' }.
export function fieldErrors(error) {
  const result = {};
  const detail = error?.data?.detail;
  if (!Array.isArray(detail)) return result;
  for (const item of detail) {
    const loc = Array.isArray(item.loc) ? item.loc.filter((p) => typeof p === 'string' && p !== 'body') : [];
    const field = loc[0];
    if (field && !result[field]) result[field] = translate(item);
  }
  return result;
}

const FIELD_NAMES = {
  inn: 'ИНН',
  product_id: 'продукт',
  amount: 'сумма',
  term_months: 'срок',
  purpose: 'цель кредита',
  code: 'код подтверждения',
  reasons: 'причины для клиента',
  comment: 'комментарий',
  approved_amount: 'сумма',
  rate: 'ставка',
  next_steps: 'что дальше',
  info_request: 'дозапрос',
  declared_revenue: 'выручка',
  has_bank_statement: 'выписка',
  has_financial_statements: 'отчётность',
};

// Сообщения pydantic приходят по-английски, на экран выводим русский текст по типу ошибки.
function translate(item) {
  const ctx = item.ctx || {};
  switch (item.type) {
    case 'missing':
      return 'Обязательное поле';
    case 'string_too_short':
      return ctx.min_length > 1 ? `Не меньше ${ctx.min_length} символов` : 'Заполните поле';
    case 'string_too_long':
      return `Не больше ${ctx.max_length} символов`;
    case 'too_short':
      return 'Добавьте хотя бы один пункт';
    case 'too_long':
      return 'Слишком много пунктов';
    case 'greater_than':
    case 'greater_than_equal':
    case 'less_than':
    case 'less_than_equal':
      return 'Значение вне допустимого диапазона';
    case 'extra_forbidden':
      return 'Это поле здесь не нужно';
    default:
      return 'Проверьте значение';
  }
}
