import { statusLabel } from '../api/statuses';

// Цвет бейджа по статусу заявки.
const STYLES = {
  manual_review: 'bg-violet-100 text-violet-800 dark:bg-violet-500/15 dark:text-violet-300',
  approved: 'bg-green-100 text-green-800 dark:bg-green-500/15 dark:text-green-300',
  issued: 'bg-green-100 text-green-800 dark:bg-green-500/15 dark:text-green-300',
  signing: 'bg-green-100 text-green-800 dark:bg-green-500/15 dark:text-green-300',
  counter_offer: 'bg-amber-100 text-amber-800 dark:bg-amber-500/15 dark:text-amber-300',
  info_requested: 'bg-sky-100 text-sky-800 dark:bg-sky-500/15 dark:text-sky-300',
  rejected: 'bg-alfa-red/10 text-alfa-red-dark',
  cancelled: 'bg-alfa-gray-100 text-alfa-gray-500',
};

// Короткие подписи для таблицы сотрудника.
const BANK_LABELS = {
  draft: 'Черновик',
  submitted: 'Отправлена',
  checking: 'Проверка',
  enrichment: 'Сбор данных',
  scoring: 'Скоринг',
  scored: 'Скоринг готов',
  manual_review: 'Ручной разбор',
  approved: 'Одобрено',
  counter_offer: 'Встречное',
  info_requested: 'Дозапрос',
  rejected: 'Отказ',
  signing: 'Подписание',
  issued: 'Выдан',
  cancelled: 'Отказ клиента',
};

export default function StatusBadge({ status, bank = false }) {
  return (
    <span className={`inline-block whitespace-nowrap rounded-full px-3 py-1 text-xs font-medium ${STYLES[status] || 'bg-alfa-gray-100 text-ink'}`}>
      {bank ? BANK_LABELS[status] || statusLabel(status) : statusLabel(status)}
    </span>
  );
}

// Грейд скоринга A–G: A–B зелёный, C–D жёлтый, E–G красный.
export function GradeBadge({ grade }) {
  if (!grade) return <span className="text-alfa-gray-500">—</span>;
  const style = 'AB'.includes(grade)
    ? 'bg-green-100 text-green-800 dark:bg-green-500/15 dark:text-green-300'
    : 'CD'.includes(grade)
      ? 'bg-amber-100 text-amber-800 dark:bg-amber-500/15 dark:text-amber-300'
      : 'bg-alfa-red/10 text-alfa-red-dark';
  return <span className={`inline-flex h-7 w-7 items-center justify-center rounded-lg text-sm font-bold ${style}`}>{grade}</span>;
}
