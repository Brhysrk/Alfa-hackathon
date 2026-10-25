import { useEffect, useState } from 'react';
import { listApplications } from '../api/client';
import { monthlyPayment } from '../utils/format';

// Правило банка из политики demo-0.3.0 (pti_cap): все платежи по кредитам, вместе с новым,
// не больше 40 % среднемесячного оборота по счёту. Окончательное решение принимает бэк.
const PTI_CAP = 0.4;
// До этой доли платёж считаем комфортным.
const COMFORT_SHARE = 0.25;

const STORAGE_PREFIX = 'monthly-revenue-';

// Калькулятор «а что если»: доля платежа в выручке и примерный шанс одобрения.
// Выручку вводит клиент. Если банк уже считал его оборот в прошлой заявке
// (decision.offer_features.monthly_revenue), подставляем его.
export default function WhatIfCalculator({ amount, term, rate, product, inn, onAmount }) {
  // Компонент пересоздаётся при смене ИНН (key), поэтому сохранённую выручку читаем сразу.
  const [revenue, setRevenue] = useState(() => readSaved(inn));
  // Платежи по другим кредитам, если бэк уже их посчитал (offer_features.bki_monthly_payment).
  const [otherPayments, setOtherPayments] = useState(0);
  const [fromBank, setFromBank] = useState(false);

  useEffect(() => {
    if (!inn) return;
    let alive = true;
    const saved = readSaved(inn);
    listApplications({ limit: 20 })
      .then((apps) => {
        const known = apps.find((a) => a.inn === inn && a.decision?.offer_features?.monthly_revenue);
        if (!alive || !known) return;
        const f = known.decision.offer_features;
        setOtherPayments(Number(f.bki_monthly_payment) || 0);
        if (!saved) {
          setRevenue(String(Math.round(f.monthly_revenue)));
          setFromBank(true);
        }
      })
      .catch(() => {});
    return () => {
      alive = false;
    };
  }, [inn]);

  function changeRevenue(text) {
    const digits = text.replace(/\D/g, '').slice(0, 12);
    setRevenue(digits);
    setFromBank(false);
    try {
      localStorage.setItem(STORAGE_PREFIX + inn, digits);
    } catch {
      // не страшно
    }
  }

  const monthly = Number(revenue);
  const payment = monthlyPayment(amount, rate, term);
  const result = monthly > 0 && payment ? estimate({ monthly, payment, otherPayments, rate, term, product }) : null;

  return (
    <div className="mt-5 rounded-2xl border-2 border-alfa-gray-100 p-4">
      <p className="font-semibold">А что если?</p>
      <p className="text-sm text-alfa-gray-500">Двигайте сумму и срок, а мы покажем нагрузку на бизнес</p>

      <label className="mt-3 block">
        <span className="text-sm text-alfa-gray-500">Выручка в месяц</span>
        <span className="mt-1 flex items-center rounded-xl bg-alfa-gray-100 px-3 h-11 border-2 border-transparent focus-within:border-ink/60 focus-within:bg-surface transition">
          <input
            value={revenue ? Number(revenue).toLocaleString('ru-RU') : ''}
            onChange={(e) => changeRevenue(e.target.value)}
            inputMode="numeric"
            placeholder="Например, 2 000 000"
            className="flex-1 min-w-0 bg-transparent outline-none"
          />
          <span className="text-alfa-gray-500">₽</span>
        </span>
      </label>
      {fromBank && <p className="mt-1 text-xs text-alfa-gray-500">Оборот по счёту из прошлой проверки банка</p>}

      {!result && (
        <p className="mt-3 text-sm text-alfa-gray-500">Укажите выручку, и мы покажем долю платежа и шанс одобрения.</p>
      )}

      {result && (
        <div className="mt-4" aria-live="polite">
          <p>
            Платёж это <span className="text-2xl font-bold">{formatShare(result.share)}</span> вашей месячной выручки
          </p>
          <ChanceMeter level={result.level} />
          <p className="mt-2 text-sm">{result.text}</p>
          {result.comfortAmount != null && result.comfortAmount < amount && (
            <button
              type="button"
              onClick={() => onAmount(result.comfortAmount)}
              className="mt-3 w-full rounded-xl bg-alfa-gray-100 px-4 h-10 text-sm font-medium hover:bg-alfa-gray-50 transition"
            >
              Подставить {formatRub(result.comfortAmount)}
            </button>
          )}
          <p className="mt-3 text-xs text-alfa-gray-500">
            Оценка по правилу банка: все платежи по кредитам не больше 40 % выручки. Решение учтёт ещё кредитную
            историю и данные о компании.
          </p>
        </div>
      )}
    </div>
  );
}

function readSaved(inn) {
  if (!inn) return '';
  try {
    return localStorage.getItem(STORAGE_PREFIX + inn) || '';
  } catch {
    return '';
  }
}

const LEVELS = {
  low: { label: 'Шанс низкий', color: 'bg-alfa-red', text: 'text-alfa-red-dark', filled: 1 },
  medium: { label: 'Шанс средний', color: 'bg-amber-500', text: 'text-amber-700 dark:text-amber-300', filled: 2 },
  high: { label: 'Шанс высокий', color: 'bg-green-600', text: 'text-green-700 dark:text-green-300', filled: 3 },
};

function ChanceMeter({ level }) {
  const l = LEVELS[level];
  return (
    <div className="mt-3">
      <div className="flex gap-1.5" role="meter" aria-valuemin={1} aria-valuemax={3} aria-valuenow={l.filled} aria-label={l.label}>
        {[1, 2, 3].map((i) => (
          <span
            key={i}
            className={`h-2 flex-1 rounded-full transition-colors duration-300 ${i <= l.filled ? l.color : 'bg-alfa-gray-100'}`}
          />
        ))}
      </div>
      <p className={`mt-1 text-sm font-semibold ${l.text}`}>{l.label}</p>
    </div>
  );
}

function estimate({ monthly, payment, otherPayments, rate, term, product }) {
  const share = payment / monthly;
  const available = PTI_CAP * monthly - otherPayments;
  const comfortAmount = roundDown(maxAmountFor(available, rate, term), product);
  const minRevenue = Number(product?.min_annual_revenue ?? 0);

  if (monthly * 12 < minRevenue) {
    return {
      share,
      level: 'low',
      text: `Для этого продукта нужна выручка от ${formatRub(minRevenue)} в год. Посмотрите продукт с меньшим порогом.`,
    };
  }
  if (payment > available) {
    return {
      share,
      level: 'low',
      comfortAmount,
      text:
        comfortAmount != null
          ? `Платёж выше допустимой нагрузки, скорее всего банк предложит меньшую сумму. На этот срок комфортно до ${formatRub(comfortAmount)}, или увеличьте срок.`
          : 'Платёж выше допустимой нагрузки даже для минимальной суммы. Попробуйте больший срок.',
    };
  }
  if (share > COMFORT_SHARE) {
    return { share, level: 'medium', text: 'Платёж в пределах нормы, но заметный для бизнеса. Больший срок снизит нагрузку.' };
  }
  return { share, level: 'high', text: 'Платёж комфортный для вашего бизнеса.' };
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
