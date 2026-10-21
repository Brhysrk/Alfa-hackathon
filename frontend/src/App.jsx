import { useState } from 'react';
import { request } from './api';
import './App.css';

const labels = {
  draft: 'Черновик', submitted: 'Заявка отправлена', scored: 'Оценка рассчитана',
  approved: 'Одобрено', counter_offer: 'Встречное предложение', info_requested: 'Нужны сведения',
  manual_review: 'Проверка сотрудником', rejected: 'Отказ', signing: 'Подписание',
  issued: 'Выдача выполнена в демо', cancelled: 'Вы отказались от предложения',
};
const rubles = value => Number(value).toLocaleString('ru-RU', { style: 'currency', currency: 'RUB' });
const blank = { inn: '', product_id: 'OBOR', amount: '1000000', term_months: 24, purpose: 'Пополнение оборотных средств' };
const fields = ['inn', 'product_id', 'amount', 'term_months', 'purpose'];

export default function App() {
  const [token, setToken] = useState('');
  const [username, setUsername] = useState('demo01@alfa-demo.test');
  const [password, setPassword] = useState('');
  const [products, setProducts] = useState([]);
  const [clients, setClients] = useState([]);
  const [applications, setApplications] = useState([]);
  const [form, setForm] = useState(blank);
  const [application, setApplication] = useState(null);
  const [info, setInfo] = useState({});
  const [code, setCode] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const product = products.find(p => p.id === form.product_id);
  const decision = application?.decision;

  async function run(work) {
    setBusy(true); setError('');
    try { await work(); } catch (e) {
      setError(e.message);
      if (e.status === 401) { setToken(''); setApplication(null); setApplications([]); }
    } finally { setBusy(false); }
  }
  function selectApplication(item) {
    setApplication(item); setInfo({}); setCode('');
    setForm(Object.fromEntries(fields.map(k => [k, item[k]])));
  }
  async function refresh(authToken = token) {
    setApplications(await request('/applications', { token: authToken }));
  }
  async function login(event) {
    event.preventDefault();
    await run(async () => {
      const auth = await request('/auth/login', { method: 'POST', body: { username, password } });
      const access = auth.access_token;
      const [catalog, personas, saved] = await Promise.all([
        request('/products'), request('/demo/clients', { token: access }), request('/applications', { token: access }),
      ]);
      setToken(access); setPassword(''); setProducts(catalog); setClients(personas); setApplications(saved);
      const persona = personas.find(c => c.login === username) || personas[0];
      setForm(Object.fromEntries(fields.map(k => [k, persona[k]])));
    });
  }
  function change(key, value) { setForm(previous => ({ ...previous, [key]: value })); }
  async function saveAndSubmit(event) {
    event.preventDefault();
    await run(async () => {
      const saved = await request(application?.status === 'draft' ? `/applications/${application.id}` : '/applications', {
        token, method: application?.status === 'draft' ? 'PATCH' : 'POST',
        body: { ...form, term_months: Number(form.term_months) },
      });
      setApplication(saved);
      try {
        selectApplication(await request(`/applications/${saved.id}/submit`, { token, method: 'POST' }));
      } finally { await refresh(); }
    });
  }
  async function action(name, body) {
    await run(async () => {
      const updated = await request(`/applications/${application.id}/${name}`, { token, method: 'POST', body });
      selectApplication(updated); await refresh();
    });
  }

  return <main>
    <header><div className="brand">А</div><div><h1>Кредитный кабинет</h1><p>Синтетическое демо команды</p></div>
      {token && <button className="secondary" disabled={busy} onClick={() => { setToken(''); setApplication(null); setApplications([]); }}>Выйти</button>}
    </header>
    <p className="notice">Расчёт выполняется по демо-данным. Пороговые правила пока не утверждены командой, подписание и выдача имитируются.</p>
    {error && <p role="alert" className="error">{error}</p>}
    {!token ? <section className="login"><h2>Вход в демо</h2><form onSubmit={login}>
      <label>Логин<input name="username" type="email" value={username} onChange={e => setUsername(e.target.value)} required /></label>
      <label>Пароль демо<input name="password" type="password" value={password} onChange={e => setPassword(e.target.value)} required /></label>
      <p>Используйте DEMO_PASSWORD из локального .env.</p><button disabled={busy}>{busy ? 'Подключаемся…' : 'Войти'}</button>
    </form></section> : <div className="layout"><div>
      <section><h2>{application?.status === 'draft' ? 'Изменить черновик' : 'Новая заявка'}</h2>
        <label>Демо-компания<select disabled={busy} value={form.inn} onChange={e => {
          const persona = clients.find(c => c.inn === e.target.value);
          setForm(Object.fromEntries(fields.map(k => [k, persona[k]]))); setApplication(null);
        }}>{!clients.some(c => c.inn === form.inn) && <option value={form.inn}>{form.inn || 'Выберите компанию'}</option>}
          {clients.map(c => <option key={c.inn} value={c.inn}>{c.name}</option>)}
        </select></label>
        <form onSubmit={saveAndSubmit}>
          <label>ИНН<input aria-label="ИНН" value={form.inn} onChange={e => change('inn', e.target.value)} required /></label>
          <label>Продукт<select value={form.product_id} onChange={e => {
            const next = products.find(p => p.id === e.target.value);
            setForm(previous => ({ ...previous, product_id: next.id, amount: next.min_amount, term_months: next.min_term_months }));
          }}>{products.map(p => <option key={p.id} value={p.id}>{p.name}</option>)}</select></label>
          {product && <p className="terms">Сумма {rubles(product.min_amount)} — {rubles(product.max_amount)}; срок {product.min_term_months}–{product.max_term_months} мес. Ставка {product.rate_from}–{product.rate_to}% годовых, расчёт по середине диапазона.</p>}
          <div className="pair"><label>Сумма, ₽<input aria-label="Сумма" type="number" step="0.01" min={product?.min_amount} max={product?.max_amount} value={form.amount} onChange={e => change('amount', e.target.value)} required /></label>
          <label>Срок, мес.<input aria-label="Срок" type="number" min={product?.min_term_months} max={product?.max_term_months} value={form.term_months} onChange={e => change('term_months', e.target.value)} required /></label></div>
          <label>Цель<textarea value={form.purpose} onChange={e => change('purpose', e.target.value)} required maxLength={500} /></label>
          <button disabled={busy}>{busy ? 'Выполняем расчёт…' : application?.status === 'draft' ? 'Сохранить и повторить оценку' : 'Отправить заявку'}</button>
        </form>
      </section>
      <section><h2>Ваши заявки</h2><button className="secondary" disabled={busy} onClick={() => run(() => refresh())}>Обновить список</button>
        {!applications.length && <p>Здесь появятся сохранённые заявки.</p>}
        {applications.map(item => <button className="application secondary" key={item.id} disabled={busy} onClick={() => selectApplication(item)}>
          {item.inn} · {rubles(item.amount)}<span>{labels[item.status]}</span></button>)}
      </section>
    </div><section className="result" aria-live="polite"><h2>{application ? labels[application.status] : 'Результат заявки'}</h2>
      {!application && <p>Выберите компанию и отправьте заявку, чтобы получить решение.</p>}
      {application && <><p className="reference">Заявка {application.id}</p><p>Вы запросили {rubles(application.amount)} на {application.term_months} мес.</p>
        {decision && <><p>{decision.reasons.join('. ')}</p>{application.status === decision.outcome && <p>{decision.next_steps}</p>}
          {decision.approved_amount && <div className="offer"><p>Предлагаемая сумма</p><h3>{rubles(decision.approved_amount)}</h3>
            <p>{decision.term_months} мес. · {decision.rate}% годовых</p><p>Платёж {rubles(decision.monthly_payment)} в месяц</p></div>}
        </>}
        {application.next_action === 'submit' && <button disabled={busy} onClick={() => action('submit')}>Повторить оценку</button>}
        {application.next_action === 'accept_or_decline' && <div className="actions"><button disabled={busy} onClick={() => action('accept')}>Принять предложение</button><button className="secondary" disabled={busy} onClick={() => action('decline')}>Отказаться</button></div>}
        {application.next_action === 'provide_info' && <form onSubmit={event => { event.preventDefault(); action('info', info); }}>
          <p>{application.info_request.message}</p>{application.info_request.fields.map(field => <label key={field.key}>
            {field.type === 'boolean' ? <><input type="checkbox" required checked={info[field.key] === true} onChange={e => setInfo(previous => ({ ...previous, [field.key]: e.target.checked }))} />{field.label}</> : <>{field.label}<input type="number" step="0.01" min="0.01" required value={info[field.key] || ''} onChange={e => setInfo(previous => ({ ...previous, [field.key]: e.target.value }))} /></>}
          </label>)}<button disabled={busy}>Отправить сведения</button>
        </form>}
        {application.next_action === 'sign' && <form onSubmit={event => { event.preventDefault(); action('sign', { code }); }}>
          <p>Демонстрационный код {application.signing_code}, внешние СМС не отправляются.</p>
          <label>Код подписания<input aria-label="Код подписания" inputMode="numeric" pattern="[0-9]{4}" maxLength={4} value={code} onChange={e => setCode(e.target.value)} required /></label><button disabled={busy}>Подписать в демо</button>
        </form>}
        <h3>История заявки</h3><ol>{application.events.map((event, index) => <li key={index}>{labels[event.status] || event.status}<time>{new Date(event.created_at).toLocaleString('ru-RU')}</time></li>)}</ol>
        {application.scoring && <details><summary>Детали оценки риска</summary><p>Баллы {application.scoring.score}, класс {application.scoring.grade}, PD {(application.scoring.pd * 100).toFixed(2)}%</p>
          {application.scoring.reasons.map(reason => <p key={reason.feature}>{reason.text}</p>)}<p>Модель {application.scoring.model_version}</p><p>Правила {decision?.policy_version} · {decision?.policy_status}</p>
        </details>}
      </>}
    </section></div>}
  </main>;
}
