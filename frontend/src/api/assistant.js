// ИИ-ассистент.
// На экране заявки вопросы уходят на бэк (POST /applications/{id}/assistant): там модель с открытыми
// весами отвечает только по фактам заявки, а без модели бэк отвечает шаблоном. В режиме моков и на
// экране выбора продукта работают простые правила ниже.
// Формат ответа для экранов: { text, product_id?, suggestions? }.
import { USE_MOCKS, askApplicationAssistant } from './client.js';
import { decisionFactors, mainAdvice } from '../utils/factors.js';
//
// question: текст вопроса клиента.
// context: где задан вопрос и что известно, например
//   { screen: 'products', products: [...] } или { screen: 'status', application: {...} }.
// Ответ: { text: 'ответ для клиента', product_id: 'OBOR' | 'INV' | 'OVD' | 'EXP' | undefined }.
// product_id означает «подсветить этот продукт» на экране выбора.

const RULES = [
  { words: ['оборуд', 'станок', 'техник', 'точк', 'транспорт', 'машин', 'расшир'], productId: 'INV',
    text: 'Для покупки оборудования или открытия точки подойдёт инвестиционный кредит: до 100 млн ₽ на срок до 7 лет, ставка от 17% годовых. Залог по решению банка.' },
  { words: ['срочн', 'быстр', 'немного', 'небольш', 'маркетинг', 'ремонт'], productId: 'EXP',
    text: 'Если деньги нужны быстро и сумма небольшая, подойдёт экспресс-кредит без залога: до 3 млн ₽ на срок до 2 лет. Ставка выше, от 24% годовых.' },
  { words: ['товар', 'закуп', 'зарплат', 'аренд', 'оборот', 'сезон', 'поставщик'], productId: 'OBOR',
    text: 'Для закупки товара и текущих расходов подойдёт кредит на пополнение оборотных средств: до 30 млн ₽ на срок до 3 лет, ставка от 19% годовых.' },
];

// history: предыдущие сообщения панели [{ from: 'user' | 'assistant', text }].
export async function askAssistant(question, context = {}, history = []) {
  if (!USE_MOCKS && context.screen === 'status' && context.application?.id) {
    const messages = [
      ...history.map((m) => ({ role: m.from === 'user' ? 'user' : 'assistant', content: String(m.text).slice(0, 1000) })),
      { role: 'user', content: String(question).slice(0, 1000) },
    ].slice(-19);
    const reply = await askApplicationAssistant(context.application.id, messages);
    return { text: reply.answer, suggestions: reply.suggestions, source: reply.source };
  }
  await new Promise((r) => setTimeout(r, 600));
  const q = String(question).toLowerCase();

  if (context.screen === 'status') return answerAboutApplication(q, context.application, context.product);

  if (q.includes('отлича') || q.includes('разниц') || q.includes('сравн')) {
    return {
      text: 'Коротко: оборотный кредит подходит для закупок и текущих расходов, до 30 млн ₽ на срок до 3 лет. Экспресс-кредит без залога даёт до 3 млн ₽ быстрее всех, но ставка выше. Инвестиционный нужен для оборудования и новых точек: до 100 млн ₽ и 7 лет. Овердрафт закрывает кассовые разрывы до 5 млн ₽.',
    };
  }

  const rule = RULES.find((r) => r.words.some((w) => q.includes(w)));
  if (rule) return { text: rule.text, product_id: rule.productId };
  return {
    text: 'Расскажите чуть подробнее: на что нужны деньги, какая примерно сумма и как быстро? Например: «Нужно 2 млн на закупку товара к сезону».',
  };
}

// Быстрые вопросы после ответа на экране заявки.
const STATUS_FOLLOW_UPS = ['Почему такое решение?', 'Как повысить шансы?', 'Что если увеличить срок?', 'Когда придут деньги?'];

function answerAboutApplication(q, app, product) {
  const d = app?.decision;
  const followUps = STATUS_FOLLOW_UPS;
  if (!d) return { text: 'Решения пока нет. Как только банк его примет, я помогу разобраться в условиях.', suggestions: followUps };
  const { helped, hurt } = decisionFactors(app.scoring, 2);
  const reasons = d.reasons?.length ? ` Главные причины: ${d.reasons.join('; ').toLowerCase().replace(/\.$/, '')}.` : '';
  const plus = helped.length ? ` В плюс сыграло: ${helped.map((f) => f.title.toLowerCase()).join(', ')}.` : '';
  const minus = hurt.length ? ` Оценку снизило: ${hurt.map((f) => f.title.toLowerCase()).join(', ')}.` : '';

  if (q.includes('шанс') || q.includes('повыс') || q.includes('улучш')) {
    const advice = mainAdvice(app, product) || hurt[0]?.advice || 'Держите выручку на расчётном счёте и платите по кредитам без просрочек';
    return { text: `${advice}.${minus}`, suggestions: followUps };
  }
  if (q.includes('срок')) {
    return {
      text: 'Чем больше срок, тем меньше платёж в месяц, и тем проще уложиться в допустимую нагрузку: все платежи по кредитам должны быть не больше 40 % месячной выручки. Переплата по процентам при этом растёт. Посчитать варианты можно в калькуляторе на форме заявки.',
      suggestions: followUps,
    };
  }
  if (q.includes('деньг') || q.includes('когда') || q.includes('придут')) {
    return {
      text: 'После того как вы примете условия и подпишете договор кодом из СМС, деньги поступят на расчётный счёт в течение дня.',
      suggestions: followUps,
    };
  }
  if (d.outcome === 'counter_offer') {
    return { text: `Банк готов выдать меньше, чем вы просили: так платёж в месяц укладывается в допустимую нагрузку на бизнес.${reasons}${plus}`, suggestions: followUps };
  }
  if (d.outcome === 'rejected') return { text: `Решение основано на данных о бизнесе и кредитной истории.${reasons}${minus}`, suggestions: followUps };
  return { text: `Условия рассчитаны по данным о вашей выручке и кредитной истории.${reasons}${plus}${minus}`, suggestions: followUps };
}
