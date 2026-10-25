import { decisionFactors, mainAdvice } from '../utils/factors';

// «Почему такое решение»: что помогло, что помешало и что сделать дальше.
// Факторы берутся из scoring.points заявки, причины из decision.reasons.
export default function DecisionFactors({ app, product, title = 'Почему такое решение', adviceTitle }) {
  const d = app.decision;
  // Когда допустимый платёж ограничил денежный поток, хвалить «чистый приток по счёту» нельзя: решение говорит обратное.
  const byCashflow = d?.capacity?.binding === 'cashflow' || (d?.reasons || []).join(' ').toLowerCase().includes('денежный поток');
  const { helped, hurt } = decisionFactors(app.scoring, 4, byCashflow ? ['account_margin'] : []);
  const advice = mainAdvice(app, product);
  // Не повторяем то, что уже сказано в главном совете: про нагрузку и про просрочки.
  const covered = new Set([
    ...(d?.outcome === 'counter_offer' ? ['pti'] : []),
    ...(advice?.includes('просроч') ? ['dpd30_count'] : []),
  ]);
  const extraTips = hurt
    .filter((f) => !covered.has(f.key))
    .map((f) => f.advice)
    .filter((t) => t && t !== advice)
    .slice(0, 2);
  const tips = advice ? [advice, ...extraTips.slice(0, 1)] : extraTips;

  return (
    <div className="mt-6 first:mt-0">
      <h3 className="text-lg font-bold">{title}</h3>
      {d?.source === 'bank' && <p className="mt-1 text-sm text-alfa-gray-500">Решение принял кредитный специалист банка</p>}
      {d?.reasons?.length > 0 && (
        <ul className="mt-2 space-y-1">
          {d.reasons.map((r) => (
            <li key={r} className="text-alfa-gray-500">
              {r}
            </li>
          ))}
        </ul>
      )}

      {(helped.length > 0 || hurt.length > 0) && (
        <div className="mt-4 grid gap-4 sm:grid-cols-2">
          <FactorColumn title="Что помогло" items={helped} good />
          <FactorColumn title="Что помешало" items={hurt} />
        </div>
      )}

      {tips.length > 0 && (
        <div className="mt-4 rounded-2xl bg-sky-50 p-4 dark:bg-sky-500/10 fade-up">
          <p className="font-semibold text-sky-900 dark:text-sky-200">
            {adviceTitle || (d?.outcome === 'counter_offer' ? 'Как получить всю сумму' : 'Что можно изменить')}
          </p>
          <ul className="mt-2 space-y-2">
            {tips.map((t) => (
              <li key={t} className="flex gap-3">
                <span className="mt-0.5 text-sky-700 dark:text-sky-300">→</span>
                <span>{t}</span>
              </li>
            ))}
          </ul>
          <p className="mt-3 text-xs text-sky-800/80 dark:text-sky-200/70">
            Подсказки считаются по платежу и допустимой нагрузке. Условия по новой заявке банк определит после повторной оценки.
          </p>
        </div>
      )}
    </div>
  );
}

function FactorColumn({ title, items, good = false }) {
  return (
    <div>
      <p className="text-sm font-semibold text-alfa-gray-500">{title}</p>
      {items.length === 0 ? (
        <p className="mt-2 text-sm text-alfa-gray-500">{good ? 'Заметных плюсов не нашлось' : 'Ничего заметного'}</p>
      ) : (
        <ul className="mt-2 space-y-2">
          {items.map((f, i) => (
            <li
              key={f.key}
              style={{ animationDelay: `${i * 80}ms` }}
              className={`fade-up flex gap-3 rounded-2xl p-3 ${
                good
                  ? 'bg-green-50 text-green-900 dark:bg-green-500/10 dark:text-green-200'
                  : 'bg-alfa-red/5 text-ink dark:bg-alfa-red/10'
              }`}
            >
              <span
                className={`mt-0.5 h-5 w-5 shrink-0 rounded-full text-xs font-bold text-white flex items-center justify-center ${
                  good ? 'bg-green-600' : 'bg-alfa-red'
                }`}
              >
                {good ? '✓' : '!'}
              </span>
              <span className="min-w-0 font-medium">{f.title}</span>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
