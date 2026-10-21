import AlfaLogo from './AlfaLogo';

// Шапка кабинета для всех экранов после входа.
export default function AppHeader({ user, onLogout }) {
  return (
    <header className="bg-white border-b border-alfa-gray-100">
      <div className="mx-auto max-w-6xl px-4 h-16 flex items-center justify-between">
        <AlfaLogo />
        <div className="flex items-center gap-4">
          {user && <span className="hidden sm:block text-alfa-gray-500">{user}</span>}
          <button
            onClick={onLogout}
            className="rounded-xl px-4 h-10 font-medium bg-alfa-gray-100 hover:bg-alfa-gray-50 transition"
          >
            Выйти
          </button>
        </div>
      </div>
    </header>
  );
}
