// Форматирование для экранов. amount с бэка приходит строкой ("1500000.00").

export function formatRub(value) {
  if (value == null || value === '') return '—';
  return `${Math.round(Number(value)).toLocaleString('ru-RU')} ₽`;
}

export function formatRate(rate) {
  if (rate == null) return '—';
  return `${Number(rate).toLocaleString('ru-RU', { maximumFractionDigits: 2 })} %`;
}

export function formatMonths(n) {
  if (n == null) return '—';
  const mod10 = n % 10;
  const mod100 = n % 100;
  if (mod10 === 1 && mod100 !== 11) return `${n} месяц`;
  if (mod10 >= 2 && mod10 <= 4 && (mod100 < 12 || mod100 > 14)) return `${n} месяца`;
  return `${n} месяцев`;
}

export function formatDateTime(iso) {
  if (!iso) return '—';
  return new Date(iso).toLocaleString('ru-RU', { day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit' });
}

export function formatTime(iso) {
  if (!iso) return '—';
  return new Date(iso).toLocaleTimeString('ru-RU', { hour: '2-digit', minute: '2-digit', second: '2-digit' });
}

// Аннуитетный платёж: P = S * r / (1 - (1 + r)^-n), r это месячная ставка.
export function monthlyPayment(amount, yearRate, months) {
  const r = yearRate / 100 / 12;
  if (!amount || !months || !yearRate) return null;
  return Math.round((amount * r) / (1 - Math.pow(1 + r, -months)));
}
