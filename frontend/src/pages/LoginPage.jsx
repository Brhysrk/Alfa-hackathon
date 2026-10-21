import { useState } from 'react';
import { login, USE_MOCKS } from '../api/client';
import { DEMO_ACCOUNTS } from '../api/mock';

// Экран входа. После успешного входа вызывает onLogin(username),
// дальше App.jsx показывает выбор продукта.
export default function LoginPage({ onLogin }) {
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [showPassword, setShowPassword] = useState(false);
  const [error, setError] = useState('');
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

  // Клик по демо-персонажу подставляет его данные и сразу входит.
  function signInAs(account) {
    setUsername(account.username);
    setPassword('demo');
    signIn(account.username, 'demo');
  }

  return (
    <div className="min-h-screen flex bg-alfa-gray-50 text-alfa-black">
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
      <main className="flex-1 flex items-center justify-center px-4 py-10">
        <div className="w-full max-w-md">
          <div className="lg:hidden mb-8 flex justify-center">
            <AlfaLogo />
          </div>

          <div className="bg-white rounded-3xl shadow-[0_8px_32px_rgba(11,31,53,0.08)] p-8">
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
                    className="text-sm font-medium text-alfa-gray-500 hover:text-alfa-black"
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

          {USE_MOCKS && <DemoAccounts onPick={signInAs} disabled={loading} />}
        </div>
      </main>
    </div>
  );
}

function Field({ label, value, onChange, type = 'text', action, ...props }) {
  return (
    <label className="block">
      <span className="text-sm text-alfa-gray-500">{label}</span>
      <div className="mt-1 flex items-center rounded-2xl bg-alfa-gray-100 px-4 h-14 border-2 border-transparent focus-within:border-alfa-black/80 focus-within:bg-white transition">
        <input
          type={type}
          value={value}
          onChange={(e) => onChange(e.target.value)}
          className="flex-1 bg-transparent outline-none text-lg"
          {...props}
        />
        {action}
      </div>
    </label>
  );
}

function DemoAccounts({ onPick, disabled }) {
  return (
    <section className="mt-6">
      <h3 className="text-sm font-semibold text-alfa-gray-500 uppercase tracking-wide">
        Демо-клиенты · пароль demo
      </h3>
      <div className="mt-3 grid gap-2">
        {DEMO_ACCOUNTS.map((account) => (
          <button
            key={account.username}
            type="button"
            disabled={disabled}
            onClick={() => onPick(account)}
            className="flex items-center justify-between gap-3 rounded-2xl bg-white px-4 py-3 text-left transition hover:shadow-[0_4px_16px_rgba(11,31,53,0.1)] disabled:opacity-60"
          >
            <span>
              <span className="block font-medium">{account.title}</span>
              <span className="block text-sm text-alfa-gray-500">{account.username}</span>
            </span>
            <span className={`shrink-0 rounded-full px-3 py-1 text-xs font-medium ${OUTCOME_STYLES[account.outcome]}`}>
              {OUTCOME_LABELS[account.outcome]}
            </span>
          </button>
        ))}
      </div>
    </section>
  );
}

const OUTCOME_LABELS = {
  approved: 'Одобрение',
  counter_offer: 'Встречное',
  info_requested: 'Дозапрос',
  rejected: 'Отказ',
  manual_review: 'Ручной разбор',
  stop_factor: 'Стоп-фактор',
};

const OUTCOME_STYLES = {
  approved: 'bg-green-100 text-green-800',
  counter_offer: 'bg-amber-100 text-amber-800',
  info_requested: 'bg-sky-100 text-sky-800',
  rejected: 'bg-alfa-red/10 text-alfa-red-dark',
  manual_review: 'bg-violet-100 text-violet-800',
  stop_factor: 'bg-alfa-gray-100 text-alfa-gray-500',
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

// Простой знак в духе Альфы: буква «А» с подчёркиванием в красном квадрате.
function AlfaLogo({ inverted = false }) {
  return (
    <div className="flex items-center gap-3">
      <div
        className={`h-11 w-11 rounded-xl flex flex-col items-center justify-center ${
          inverted ? 'bg-white text-alfa-red' : 'bg-alfa-red text-white'
        }`}
      >
        <span className="text-2xl font-bold leading-none">А</span>
        <span className={`mt-0.5 h-[3px] w-5 rounded ${inverted ? 'bg-alfa-red' : 'bg-white'}`} />
      </div>
      <span className={`text-xl font-bold ${inverted ? 'text-white' : 'text-alfa-black'}`}>
        Кредитный кабинет
      </span>
    </div>
  );
}
