// Факторы решения для клиента. Строятся из полей, которые бэк уже отдаёт в заявке:
// scoring.points (баллы скоркарты по каждому фактору и средний балл), scoring.reasons
// и decision (в том числе decision.capacity: допустимый платёж по нагрузке и по денежному потоку).
// Тексты и советы для клиента держим здесь, бэк их не присылает.
import { monthlyPayment } from './format';

// good: как звучит фактор, если он помог; bad: если помешал; advice: что сделать клиенту.
const FACTORS = {
  account_margin: {
    good: 'Хороший чистый приток денег по счёту',
    bad: 'Небольшой чистый приток денег по счёту',
    advice: 'Проводите выручку через расчётный счёт, чтобы поступлений было заметно больше списаний',
  },
  turnover_cv: {
    good: 'Стабильные обороты из месяца в месяц',
    bad: 'Обороты сильно меняются от месяца к месяцу',
    advice: 'Проводите всю выручку через один счёт, так обороты выглядят ровнее',
  },
  tax_debt_amount: {
    good: 'Нет долгов перед налоговой',
    bad: 'Есть налоговая задолженность',
    advice: 'Погасите долг перед налоговой и подайте заявку снова, это самый быстрый способ повысить оценку',
  },
  dpd30_count: {
    good: 'Без просрочек по кредитам',
    bad: 'Были просрочки по кредитам',
    advice: 'Платите по текущим кредитам вовремя: каждый месяц без просрочек улучшает кредитную историю',
  },
  business_age_years: {
    good: 'Бизнес работает давно',
    bad: 'Бизнес работает недавно',
    advice: 'Начните с небольшой суммы: вовремя погашенный кредит поможет получить больше в следующий раз',
  },
  pti: {
    good: 'Платёж комфортен для вашего оборота',
    bad: 'Платёж высокий для вашего оборота',
    advice: 'Уменьшите сумму или увеличьте срок: все платежи по кредитам должны укладываться в 40 % месячных поступлений и в денежный поток по счёту',
  },
  arbitration_cases: {
    good: 'Нет арбитражных споров',
    bad: 'Есть арбитражные споры',
    advice: 'Закройте споры или подготовьте пояснения по ним для специалиста',
  },
  log_revenue_12m: {
    good: 'Крупная выручка за год',
    bad: 'Небольшая выручка за год',
    advice: 'Проводите всю выручку через расчётный счёт, чтобы банк видел реальный оборот бизнеса',
  },
  equity_ratio: {
    good: 'Высокая доля собственного капитала',
    bad: 'Мало данных о собственном капитале',
    advice: 'Приложите свежую бухгалтерскую отчётность, она покажет устойчивость бизнеса',
  },
  inquiries_30d: {
    good: 'Нет частых заявок в другие банки',
    bad: 'Много заявок в другие банки за месяц',
    advice: 'Не подавайте заявки сразу в несколько банков: частые запросы снижают оценку',
  },
};

// Разница с средним баллом, начиная с которой фактор считаем заметным.
const MIN_GAP = 3;

// { helped: [{ key, title }], hurt: [{ key, title, detail, advice }] }, самые сильные факторы первыми.
// skipHelped: факторы, которые не стоит хвалить, чтобы не противоречить решению (см. DecisionFactors).
export function decisionFactors(scoring, limit = 4, skipHelped = []) {
  const points = scoring?.points || {};
  const details = Object.fromEntries((scoring?.reasons || []).map((r) => [r.feature, r]));
  const rows = Object.entries(points)
    .filter(([key]) => FACTORS[key])
    .map(([key, p]) => ({ key, gap: p.points - p.avg_points, full: p.max_points > 0 && p.points === p.max_points }));

  const helped = rows
    .filter((r) => !skipHelped.includes(r.key))
    .filter((r) => r.gap >= MIN_GAP || (r.full && r.gap > 0))
    .sort((a, b) => b.gap - a.gap)
    .slice(0, limit)
    .map((r) => ({ key: r.key, title: FACTORS[r.key].good }));

  const hurt = rows
    .filter((r) => r.gap <= -MIN_GAP || details[r.key])
    .sort((a, b) => a.gap - b.gap)
    .slice(0, limit)
    .map((r) => ({
      key: r.key,
      title: details[r.key]?.text || FACTORS[r.key].bad,
      detail: details[r.key]?.detail,
      advice: FACTORS[r.key].advice,
    }));

  return { helped, hurt };
}

// Главный совет, что сделать, чтобы одобрили. product нужен для лимитов срока и суммы.
export function mainAdvice(app, product) {
  const d = app.decision;
  if (!d) return null;

  // Встречное предложение: допустимый платёж задаёт decision.capacity (меньшее из ограничений по доле оборота и по
  // денежному потоку), без него берём платёж по предложению. Ищем срок, на котором запрошенная сумма укладывается в него.
  if (d.outcome === 'counter_offer' && d.source !== 'bank' && d.monthly_payment && d.rate) {
    const amount = Number(app.amount);
    const limit = allowedPayment(d);
    const maxTerm = product?.max_term_months ?? app.term_months;
    for (let months = app.term_months + 1; months <= maxTerm; months++) {
      if (monthlyPayment(amount, d.rate, months) <= limit) {
        return `Чтобы получить всю сумму, подайте заявку на ${months} мес.: платёж будет около ${formatRub(
          monthlyPayment(amount, d.rate, months),
        )} в месяц, и по расчёту он уложится в допустимую нагрузку; банк оценит новую заявку заново`;
      }
    }
    // Вся сумма не помещается даже на максимальный срок: показываем, сколько можно взять на нём.
    const r = d.rate / 100 / 12;
    const best = Math.floor(((limit * (1 - Math.pow(1 + r, -maxTerm))) / r) / 10000) * 10000;
    if (maxTerm > app.term_months && best > Number(d.approved_amount)) {
      return `Вся сумма не укладывается в допустимую нагрузку. Если подать заявку на ${maxTerm} мес., можно получить до ${formatRub(
        best,
      )} с тем же платежом около ${formatRub(limit)} в месяц (по расчёту; банк оценит заявку заново)`;
    }
    return `Вся сумма не укладывается в допустимую нагрузку. Примите ${formatRub(
      d.approved_amount,
    )} сейчас: вовремя погашенный кредит может помочь получить больше в следующий раз`;
  }

  if (d.outcome === 'approved' || app.status === 'issued' || app.status === 'signing') return null;

  const text = (d.reasons || []).join(' ').toLowerCase();
  if (d.outcome === 'rejected' && text.includes('денежный поток')) {
    return 'Чистый приток по счёту (поступления минус списания) пока не покрывает платежи по текущим кредитам и новый платёж. Подайте заявку, когда приток вырастет или платежи по другим кредитам уменьшатся, либо выберите продукт на меньшую сумму';
  }
  if (text.includes('ликвидац') || text.includes('банкрот') || text.includes('дисквалиф')) {
    return 'Пока по компании идёт ликвидация, банкротство или действует дисквалификация руководителя, кредит выдать нельзя. Вернитесь, когда ограничение снимут';
  }
  if (text.includes('просроч')) {
    return 'Погасите текущую просрочку и несколько месяцев платите по кредитам вовремя, после этого подайте заявку снова';
  }
  if (text.includes('оборот по счёту ниже') || text.includes('выручк')) {
    return 'Выберите продукт с меньшим порогом выручки, например экспресс-кредит, или проведите больше выручки через расчётный счёт';
  }
  if (text.includes('должен работать')) {
    return 'Выберите продукт для молодого бизнеса, например экспресс-кредит: ему достаточно 3 месяцев работы';
  }
  const top = decisionFactors(app.scoring, 1).hurt[0];
  return top?.advice ?? null;
}

// Допустимый платёж по новому кредиту из решения: меньшее из ограничений, иначе платёж по предложению банка.
function allowedPayment(decision) {
  const cap = decision.capacity;
  const values = [cap?.pti_available, cap?.cashflow_available].filter((v) => v != null).map(Number).filter(Number.isFinite);
  return values.length ? Math.min(...values) : Number(decision.monthly_payment);
}

function formatRub(value) {
  return `${Math.round(Number(value)).toLocaleString('ru-RU')} ₽`;
}
