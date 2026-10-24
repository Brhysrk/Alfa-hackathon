// Статусы заявки (docs/api-contract.md, docs/application-states.md).
// После submit заявка идёт по этапам submitted, checking, enrichment, scoring (статус показывает
// текущий этап) и приходит к одному из исходов: approved, counter_offer, info_requested, rejected
// или manual_review. Если проверка остановилась, статус остаётся submitted, а next_action = retry_check.
export const STATUSES = {
  draft: { label: 'Черновик', final: false, waitsForClient: true },
  submitted: { label: 'Заявка отправлена', final: false, waitsForClient: false },
  checking: { label: 'Проверяем заявку', final: false, waitsForClient: false },
  enrichment: { label: 'Запрашиваем данные о компании', final: false, waitsForClient: false },
  scoring: { label: 'Оцениваем риск', final: false, waitsForClient: false },
  scored: { label: 'Оценка риска готова', final: false, waitsForClient: false },
  manual_review: { label: 'Заявку смотрит кредитный специалист', final: false, waitsForClient: false },
  approved: { label: 'Одобрено', final: false, waitsForClient: true },
  counter_offer: { label: 'Встречное предложение', final: false, waitsForClient: true },
  info_requested: { label: 'Нужны дополнительные данные', final: false, waitsForClient: true },
  rejected: { label: 'Отказ', final: true, waitsForClient: false },
  signing: { label: 'Ожидает подписания', final: false, waitsForClient: true },
  issued: { label: 'Кредит выдан', final: true, waitsForClient: false },
  cancelled: { label: 'Вы отказались от предложения', final: true, waitsForClient: false },
};

// Подписи этапов для подробной истории (events: [{ status, created_at }]).
export const STAGES = {
  draft: 'Черновик создан',
  submitted: 'Заявка отправлена',
  checking: 'Проверка заявки',
  enrichment: 'Запрос данных: ЕГРЮЛ, ФНС, суды, БКИ, обороты по счёту',
  scoring: 'Оценка риска',
  scored: 'Оценка риска готова',
  manual_review: 'Заявка передана кредитному специалисту',
  approved: 'Кредит одобрен',
  counter_offer: 'Банк предложил другие условия',
  info_requested: 'Банк запросил дополнительные данные',
  rejected: 'Отказ',
  signing: 'Условия приняты, ждём подписания',
  issued: 'Кредит выдан',
  cancelled: 'Клиент отказался от предложения',
};

// Что заявка ждёт от клиента: поле next_action в ответе бэка.
export const NEXT_ACTIONS = {
  submit: 'Отправить заявку',
  wait_check: 'Ждать окончания проверки',
  retry_check: 'Повторить проверку',
  provide_info: 'Дополнить данные',
  accept_or_decline: 'Принять или отклонить предложение',
  sign: 'Подписать договор',
  wait_review: 'Ждать решения специалиста',
  none: 'Действий не требуется',
};

export function statusLabel(status) {
  return STATUSES[status]?.label ?? status;
}

export function isFinal(status) {
  return STATUSES[status]?.final ?? false;
}

// Пока заявка не финальная и не ждёт действия клиента, её нужно опрашивать: идёт конвейер или
// решение принимает сотрудник в другой вкладке. После сбоя проверки (retry_check) опрашивать
// нечего: заявка ждёт нажатия «Повторить проверку».
export function shouldPoll(app) {
  if (app.next_action === 'retry_check') return false;
  const s = STATUSES[app.status];
  return s ? !s.final && !s.waitsForClient : false;
}
