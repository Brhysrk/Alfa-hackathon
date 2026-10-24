// Загрузка уже открытой части списка. Сервер отдаёт не больше PAGE записей за запрос, поэтому диапазон читается
// несколькими запросами подряд: обновление списка из 120 строк возвращает 120 строк, а не первые 100.
export const SERVER_PAGE = 100;

// fetchPage({ limit, offset }) -> массив. Возвращает до count записей с начала списка.
export async function loadRange(fetchPage, count) {
  const items = [];
  while (items.length < count) {
    const limit = Math.min(SERVER_PAGE, count - items.length);
    const chunk = await fetchPage({ limit, offset: items.length });
    items.push(...chunk);
    if (chunk.length < limit) break;
  }
  return items;
}
