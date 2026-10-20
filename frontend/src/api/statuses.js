// Статусы заявки: подписи для клиента и признаки «финальный» и «ждёт клиента».
// Список соответствует docs/api-contract.md (часть 1 и предложения части 2)
// и статусной модели из «Архитектура и план кредитного кабинета» (checking, enrichment, scoring, manual_review).
export const STATUSES = {
  draft: { label: 'Черновик', final: false, waitsForClient: true },
  submitted: { label: 'Заявка отправлена', final: false, waitsForClient: false },
  checking: { label: 'Проверяем полноту данных', final: false, waitsForClient: false },
  enrichment: { label: 'Запрашиваем данные о бизнесе', final: false, waitsForClient: false },
  scoring: { label: 'Оцениваем риск', final: false, waitsForClient: false },
  manual_review: { label: 'Заявку смотрит кредитный специалист', final: false, waitsForClient: false },
  scored: { label: 'Оценка риска готова', final: false, waitsForClient: false },
  approved: { label: 'Одобрено', final: false, waitsForClient: true },
  counter_offer: { label: 'Встречное предложение', final: false, waitsForClient: true },
  info_requested: { label: 'Нужны дополнительные данные', final: false, waitsForClient: true },
  rejected: { label: 'Отказ', final: true, waitsForClient: false },
  signing: { label: 'Ожидает подписания', final: false, waitsForClient: true },
  issued: { label: 'Кредит выдан', final: true, waitsForClient: false },
  cancelled: { label: 'Вы отказались от предложения', final: true, waitsForClient: false },
};

// Этапы обработки, которые пишутся в history. Их проигрывает трекер на экране.
export const STAGES = {
  draft: 'Черновик создан',
  submitted: 'Заявка отправлена',
  checking: 'Проверяем полноту данных',
  enrichment: 'Запрашиваем данные ЕГРЮЛ/ЕГРИП, ФНС и БКИ',
  scoring: 'Оцениваем риск',
  scored: 'Оценка риска готова',
  stop_factor: 'Найден стоп-фактор, скоринг не проводился',
  revenue_mismatch: 'Выручка по выписке расходится с анкетой',
  manual_review: 'Заявка передана кредитному специалисту',
  decision: 'Решение принято',
  info_received: 'Получили дополнительные данные',
  signing: 'Условия приняты, ждём подписания',
  issued: 'Кредит выдан',
  cancelled: 'Клиент отказался от предложения',
};

export function statusLabel(status) {
  return STATUSES[status]?.label ?? status;
}

export function isFinal(status) {
  return STATUSES[status]?.final ?? false;
}

// Пока заявка не финальная и не ждёт действия клиента, её нужно опрашивать.
export function shouldPoll(status) {
  const s = STATUSES[status];
  return s ? !s.final && !s.waitsForClient : false;
}
