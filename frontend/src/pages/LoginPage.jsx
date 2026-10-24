import { useState } from 'react';
import { login, USE_MOCKS } from '../api/client';
import AlfaLogo from '../components/AlfaLogo';
import MockBanner from '../components/MockBanner';
import ThemeToggle from '../components/ThemeToggle';

// Экран входа. После успешного входа вызывает onLogin(username),
// дальше App.jsx показывает выбор продукта.
export default function LoginPage({ onLogin, notice = '' }) {
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [showPassword, setShowPassword] = useState(false);
  const [error, setError] = useState(notice);
  const [loading, setLoading] = useState(false);

  async function signIn(name, pass) {
    setError('');
    if (!name.trim() || !pass) {
      setError('Введите логин и пароль');
      return;
    }
    setLoading(true);
    try {
      await login(name.trim(), pass);
      onLogin?.(name.trim());
    } catch (e) {
      setError(e.status === 401 ? 'Неверный логин или пароль' : e.message);
    } finally {
      setLoading(false);
    }
  }

  function handleSubmit(event) {
    event.preventDefault();
    signIn(username, password);
  }

  // Клик по демо-учётке подставляет логин и сразу входит. На моках пароль всегда demo,
  // с настоящим бэком пароль общий и лежит в .env (DEMO_PASSWORD): его берём из
  // VITE_DEMO_PASSWORD, если он задан, иначе из поля «Пароль».
  function pick(account) {
    setUsername(account.username);
    const pass = USE_MOCKS ? 'demo' : DEMO_PASSWORD || password;
    if (!pass) {
      setError('Введите пароль демо-учёток (DEMO_PASSWORD из .env) и выберите учётку ещё раз');
      return;
    }
    setPassword(pass);
    signIn(account.username, pass);
  }

  return (
    <div className="min-h-screen bg-alfa-gray-50 text-ink">
    <MockBanner />
    <div className="min-h-screen flex">
      {/* Левая красная панель, на узком экране скрыта */}
      <aside className="hidden lg:flex lg:w-[44%] flex-col justify-between bg-alfa-red text-white p-12">
        <AlfaLogo inverted />
        <div className="max-w-md">
          <h1 className="text-4xl font-bold leading-tight">
            Кредит для бизнеса без визита в&nbsp;банк
          </h1>
          <p className="mt-4 text-lg text-white/85">
            Выберите продукт, отправьте заявку и следите за решением онлайн. На каждом шаге
            подскажем, что делать дальше.
          </p>
          <ul className="mt-10 space-y-4">
            <Benefit title="Решение за несколько минут" text="Данные о компании соберём сами из открытых источников" />
            <Benefit title="Понятные условия" text="Покажем платёж в месяц и объясним причины решения" />
            <Benefit title="Всё в одном окне" text="От заявки до выдачи денег на расчётный счёт" />
          </ul>
        </div>
        <p className="text-sm text-white/70">Прототип для хакатона «Альфа-Будущее». Данные синтетические.</p>
      </aside>

      {/* Форма */}
      <main className="relative flex-1 min-w-0 flex items-center justify-center px-4 py-10">
        <ThemeToggle className="absolute top-4 right-4" />
        <div className="w-full max-w-md">
          <div className="lg:hidden mb-8 flex justify-center">
            <AlfaLogo />
          </div>

          <div className="bg-surface rounded-3xl shadow-[0_8px_32px_rgba(11,31,53,0.08)] p-8">
            <h2 className="text-2xl font-bold">Вход в кредитный кабинет</h2>
            <p className="mt-1 text-alfa-gray-500">Для предпринимателей и компаний</p>

            <form onSubmit={handleSubmit} className="mt-8 space-y-4" noValidate>
              <Field
                label="Логин"
                value={username}
                onChange={setUsername}
                autoComplete="username"
                autoFocus
              />
              <Field
                label="Пароль"
                type={showPassword ? 'text' : 'password'}
                value={password}
                onChange={setPassword}
                autoComplete="current-password"
                action={
                  <button
                    type="button"
                    onClick={() => setShowPassword((v) => !v)}
                    className="text-sm font-medium text-alfa-gray-500 hover:text-ink"
                  >
                    {showPassword ? 'Скрыть' : 'Показать'}
                  </button>
                }
              />

              {error && (
                <p role="alert" className="rounded-xl bg-alfa-red/10 px-4 py-3 text-sm text-alfa-red-dark">
                  {error}
                </p>
              )}

              <button
                type="submit"
                disabled={loading}
                className="w-full h-14 rounded-2xl bg-alfa-red text-white font-semibold text-lg transition hover:bg-alfa-red-dark disabled:opacity-60 disabled:cursor-wait"
              >
                {loading ? 'Входим…' : 'Войти'}
              </button>
            </form>
          </div>

          <DemoAccounts
            accounts={DEMO_ACCOUNTS}
            hint={USE_MOCKS ? 'пароль demo' : 'пароль из .env'}
            onPick={pick}
            disabled={loading}
          />
        </div>
      </main>
    </div>
    </div>
  );
}

function Field({ label, value, onChange, type = 'text', action, ...props }) {
  return (
    <label className="block">
      <span className="text-sm text-alfa-gray-500">{label}</span>
      <div className="mt-1 flex items-center rounded-2xl bg-alfa-gray-100 px-4 h-14 border-2 border-transparent focus-within:border-ink/60 focus-within:bg-surface transition">
        <input
          type={type}
          value={value}
          onChange={(e) => onChange(e.target.value)}
          className="flex-1 min-w-0 bg-transparent outline-none text-lg"
          {...props}
        />
        {action}
      </div>
    </label>
  );
}

const DEMO_PASSWORD = import.meta.env.VITE_DEMO_PASSWORD || '';

// Демо-учётки, одинаковые для моков и настоящего бэка.
// outcome: исход типовой заявки компании на настоящем backend (политика demo-0.5.0), mockOutcome: исход в режиме заглушек.
// Заглушки записаны с прежней версии политики и не пересчитывают решение, поэтому исходы местами отличаются.
// Ручной разбор решает сотрудник.
const DEMO_ACCOUNTS = [
  { username: 'manager01@alfa-demo.test', title: 'Кредитный специалист', role: 'bank' },
  { username: 'demo01@alfa-demo.test', title: 'ООО «Ромашка Логистик»', outcome: 'counter_offer', mockOutcome: 'approved' },
  { username: 'demo02@alfa-demo.test', title: 'ИП Петров А. В.', outcome: 'rejected', mockOutcome: 'counter_offer' },
  {
    username: 'demo03@alfa-demo.test',
    title: 'ООО «Вектор Строй»',
    outcome: 'info_requested',
    note: 'БКИ не отвечает с первого раза: проверка повторяет запрос сама',
  },
  { username: 'demo04@alfa-demo.test', title: 'ООО «Гермес Трейд»', outcome: 'rejected' },
  { username: 'demo05@alfa-demo.test', title: 'ООО «Старт Ап»', outcome: 'rejected' },
  { username: 'demo06@alfa-demo.test', title: 'ИП Иванова М. С.', outcome: 'manual_review' },
  { username: 'demo07@alfa-demo.test', title: 'ООО «Эталон Продукт»', outcome: 'rejected', mockOutcome: 'approved' },
  {
    username: 'demo08@alfa-demo.test',
    title: 'ООО «Техно Маш»',
    outcome: 'retry',
    mockOutcome: 'approved',
    note: 'ФНС недоступна: проверка остановится, после «Повторить» придёт встречное предложение',
  },
  { username: 'demo09@alfa-demo.test', title: 'ИП Сидоров Н. А.', outcome: 'manual_review' },
  { username: 'demo10@alfa-demo.test', title: 'ООО «Берег»', outcome: 'rejected' },
  { username: 'demo11@alfa-demo.test', title: 'ООО «Кофеин»', outcome: 'manual_review' },
  { username: 'demo12@alfa-demo.test', title: 'ИП Козлова А. Д.', outcome: 'info_requested' },
];

function DemoAccounts({ accounts, hint, onPick, disabled }) {
  return (
    <section className="mt-6">
      <h3 className="text-sm font-semibold text-alfa-gray-500 uppercase tracking-wide">
        Демо-учётки · {hint}
      </h3>
      <div className="mt-3 grid gap-2">
        {accounts.map((account) => (
          <button
            key={account.username}
            type="button"
            disabled={disabled}
            onClick={() => onPick(account)}
            className="flex items-center justify-between gap-3 rounded-2xl bg-surface px-4 py-3 text-left transition hover:shadow-[0_4px_16px_rgba(11,31,53,0.1)] disabled:opacity-60"
          >
            <span>
              <span className="block font-medium">{account.title}</span>
              <span className="block text-sm text-alfa-gray-500">{account.username}</span>
              {!USE_MOCKS && account.note && <span className="block text-xs text-alfa-gray-500">{account.note}</span>}
            </span>
            <span className={`shrink-0 rounded-full px-3 py-1 text-xs font-medium ${OUTCOME_STYLES[outcomeOf(account)]}`}>
              {OUTCOME_LABELS[outcomeOf(account)]}
            </span>
          </button>
        ))}
      </div>
    </section>
  );
}

function outcomeOf(account) {
  if (account.role === 'bank') return 'bank';
  return USE_MOCKS ? (account.mockOutcome ?? account.outcome) : account.outcome;
}

const OUTCOME_LABELS = {
  approved: 'Одобрение',
  counter_offer: 'Встречное',
  info_requested: 'Дозапрос',
  rejected: 'Отказ',
  manual_review: 'Ручной разбор',
  retry: 'Сбой ФНС, повтор',
  bank: 'Сотрудник банка',
};

const OUTCOME_STYLES = {
  approved: 'bg-green-100 text-green-800 dark:bg-green-500/15 dark:text-green-300',
  counter_offer: 'bg-amber-100 text-amber-800 dark:bg-amber-500/15 dark:text-amber-300',
  info_requested: 'bg-sky-100 text-sky-800 dark:bg-sky-500/15 dark:text-sky-300',
  rejected: 'bg-alfa-red/10 text-alfa-red-dark',
  manual_review: 'bg-violet-100 text-violet-800 dark:bg-violet-500/15 dark:text-violet-300',
  retry: 'bg-alfa-gray-100 text-ink',
  bank: 'bg-alfa-black text-white',
};

function Benefit({ title, text }) {
  return (
    <li className="flex gap-3">
      <span className="mt-1 h-5 w-5 shrink-0 rounded-full bg-white text-alfa-red flex items-center justify-center text-xs font-bold">
        ✓
      </span>
      <span>
        <span className="block font-semibold">{title}</span>
        <span className="block text-white/80">{text}</span>
      </span>
    </li>
  );
}
