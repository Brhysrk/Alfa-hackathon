import AlfaLogo from './AlfaLogo';
import ThemeToggle from './ThemeToggle';

// Шапка кабинета для всех экранов после входа.
export default function AppHeader({ user, subtitle, onLogout }) {
  return (
    <header className="bg-surface border-b border-alfa-gray-100">
      <div className="mx-auto max-w-6xl px-4 h-16 flex items-center justify-between">
        <div className="flex items-center gap-3 min-w-0">
          <AlfaLogo />
          {subtitle && (
            <span className="hidden md:inline rounded-full bg-alfa-black px-3 py-1 text-xs font-medium text-white">{subtitle}</span>
          )}
        </div>
        <div className="flex items-center gap-3">
          {user && <span className="hidden sm:block text-alfa-gray-500">{user}</span>}
          <ThemeToggle />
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
