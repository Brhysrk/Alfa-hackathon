// Общая ошибка API. Её бросают и client.js, и mock.js,
// поэтому страницы обрабатывают ошибки одинаково в обоих режимах.
export class ApiError extends Error {
  constructor(status, message, data = null) {
    super(message);
    this.name = 'ApiError';
    this.status = status; // HTTP-код: 401, 404, 409, 422, 503...
    this.data = data; // тело ответа сервера, если оно было
  }
}

// Тексты по умолчанию для экрана, если сервер не прислал свой.
export const ERROR_MESSAGES = {
  0: 'Нет связи с сервером. Проверьте подключение и попробуйте ещё раз',
  401: 'Нужно войти заново',
  404: 'Заявка не найдена',
  403: 'Недостаточно прав для этого действия',
  409: 'Заявку уже нельзя изменить в этом статусе',
  422: 'Проверьте правильность заполнения полей',
  503: 'Оценка временно недоступна, ваш черновик сохранён',
};

// Достаёт ошибки по полям из ответа 422 в виде { amount: 'текст', inn: 'текст' }.
// Формат 422 с бэком ещё не согласован. Здесь разбирается формат FastAPI:
// { detail: [{ loc: ['body', 'amount'], msg: '...' }] }.
export function fieldErrors(error) {
  const result = {};
  const detail = error?.data?.detail;
  if (!Array.isArray(detail)) return result;
  for (const item of detail) {
    const field = Array.isArray(item.loc) ? item.loc[item.loc.length - 1] : null;
    if (field && !result[field]) result[field] = item.msg;
  }
  return result;
}
