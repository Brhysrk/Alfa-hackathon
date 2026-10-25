import { monthlyPayment } from '../utils/format';

// Доля платежа, до которой он комфортно помещается в ориентировочный лимит.
const COMFORT_SHARE = 0.7;

// Калькулятор «А что если?»: как выбранные сумма и срок соотносятся с ориентировочным лимитом платежа клиента.
// Лимит берётся из банка (GET /me/offers: «вам предварительно доступно до …» по оборотам и денежному потоку счёта,
// с учётом платежей по уже действующим кредитам), выручку вводить не нужно. Окончательное решение принимает банк
// после проверки реестров и кредитной истории.
// offer: предложение по этому продукту из getOffers(), product: продукт с base_rate и лимитами, rate: ставка в %.
export default function WhatIfCalculator({ amount, term, rate, product, offer, onAmount }) {
  if (!offer) return null;

  if (!offer.eligible) {
    return (
      <Box>
        <p className="text-sm">Сейчас этот продукт недоступен: {offer.reason?.toLowerCase()}.</p>
      </Box>
    );
  }

  // Платёж, который лимит допускает: платёж по предложенной сумме на опорный срок по той же ставке.
  const limit = monthlyPayment(Number(offer.available_amount), rate, offer.reference_term_months);
  const payment = monthlyPayment(amount, rate, term);
  if (!limit || !payment) return null;

  const share = payment / limit;
  const level = share <= COMFORT_SHARE ? 'high' : share <= 1 ? 'medium' : 'low';
  const comfortAmount = roundDown(maxAmountFor(limit, rate, term), product);
  const text = {
    high: 'Платёж помещается в ориентировочный лимит с запасом.',
    medium: 'Платёж помещается в ориентировочный лимит, но занимает его почти целиком. Больший срок снизит нагрузку.',
    low:
      comfortAmount != null
        ? `Платёж выше ориентировочного лимита, скорее всего банк предложит меньшую сумму. На этот срок по лимиту получится до ${formatRub(comfortAmount)}, или увеличьте срок.`
        : 'Платёж выше ориентировочного лимита даже для минимальной суммы. Попробуйте больший срок.',
  }[level];

  return (
    <Box>
      <p>
        Платёж это <span className="text-2xl font-bold">{formatShare(share)}</span> ориентировочного лимита платежа
      </p>
      <p className="text-sm text-alfa-gray-500">Лимит около {formatRub(limit)} в месяц</p>
      <ChanceMeter level={level} />
      <p className="mt-2 text-sm" aria-live="polite">
        {text}
      </p>
      {level === 'low' && comfortAmount != null && comfortAmount < amount && (
        <button
          type="button"
          onClick={() => onAmount(comfortAmount)}
          className="mt-3 w-full rounded-xl bg-alfa-gray-100 px-4 h-10 text-sm font-medium hover:bg-alfa-gray-50 transition"
        >
          Подставить {formatRub(comfortAmount)}
        </button>
      )}
      <p className="mt-3 text-xs text-alfa-gray-500">
        Ориентир по оборотам и денежному потоку вашего счёта за 12 месяцев, как «Вам предварительно доступно» в
        каталоге. Он не учитывает кредиты в других банках: их банк увидит только после вашего согласия, поэтому итоговая
        сумма может быть меньше.
      </p>
    </Box>
  );
}

function Box({ children }) {
  return (
    <div className="mt-5 rounded-2xl border-2 border-alfa-gray-100 p-4">
      <p className="font-semibold">А что если?</p>
      <p className="mb-3 text-sm text-alfa-gray-500">Двигайте сумму и срок, а мы покажем нагрузку на ваш лимит</p>
      {children}
    </div>
  );
}

const LEVELS = {
  low: { label: 'Выше лимита', color: 'bg-alfa-red', text: 'text-alfa-red-dark', filled: 1 },
  medium: { label: 'Близко к лимиту', color: 'bg-amber-500', text: 'text-amber-700 dark:text-amber-300', filled: 2 },
  high: { label: 'С запасом', color: 'bg-green-600', text: 'text-green-700 dark:text-green-300', filled: 3 },
};

function ChanceMeter({ level }) {
  const l = LEVELS[level];
  return (
    <div className="mt-3">
      <div className="flex gap-1.5" role="meter" aria-valuemin={1} aria-valuemax={3} aria-valuenow={l.filled} aria-label={l.label}>
        {[1, 2, 3].map((i) => (
          <span key={i} className={`h-2 flex-1 rounded-full transition-colors duration-300 ${i <= l.filled ? l.color : 'bg-alfa-gray-100'}`} />
        ))}
      </div>
      <p className={`mt-1 text-sm font-semibold ${l.text}`}>{l.label}</p>
    </div>
  );
}

// Максимальная сумма, платёж по которой не превышает payment.
function maxAmountFor(payment, yearRate, months) {
  if (payment <= 0 || !yearRate || !months) return 0;
  const r = yearRate / 100 / 12;
  return (payment * (1 - Math.pow(1 + r, -months))) / r;
}

// Округляем вниз до 10 000 ₽ и не выходим за лимиты продукта.
function roundDown(value, product) {
  const min = Number(product?.min_amount ?? 0);
  const max = Number(product?.max_amount ?? Infinity);
  const rounded = Math.floor(value / 10000) * 10000;
  if (rounded < min) return null;
  return Math.min(rounded, max);
}

function formatShare(share) {
  const pct = share * 100;
  return `${pct.toLocaleString('ru-RU', { maximumFractionDigits: pct < 10 ? 1 : 0 })} %`;
}

function formatRub(n) {
  return `${Math.round(n).toLocaleString('ru-RU')} ₽`;
}
