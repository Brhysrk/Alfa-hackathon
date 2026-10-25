import AlfaLogo from './AlfaLogo';
import ThemeToggle from './ThemeToggle';

// Шапка кабинета для всех экранов после входа. links: [{ label, path, active }].
// На узком экране разделы переходят на вторую строку, чтобы страница не шире экрана.
export default function AppHeader({ user, subtitle, links = [], onLogout }) {
  return (
    <header className="bg-surface border-b border-alfa-gray-100">
      <div className="mx-auto max-w-6xl px-4 min-h-16 py-2 flex flex-wrap items-center gap-x-4 gap-y-1">
        <div className="flex items-center gap-6 min-w-0 mr-auto sm:mr-0">
          <AlfaLogo />
          {subtitle && (
            <span className="hidden md:inline rounded-full bg-alfa-black px-3 py-1 text-xs font-medium text-white">{subtitle}</span>
          )}
        </div>
        <nav className="order-last w-full flex items-center gap-1 overflow-x-auto sm:order-none sm:w-auto sm:mr-auto sm:ml-2" aria-label="Разделы кабинета">
          {links.map((link) => (
            <a
              key={link.path}
              href={`#${link.path}`}
              aria-current={link.active ? 'page' : undefined}
              className={`rounded-xl px-3 h-10 flex items-center font-medium whitespace-nowrap transition ${
                link.active ? 'bg-alfa-gray-100' : 'text-alfa-gray-500 hover:text-ink'
              }`}
            >
              {link.label}
            </a>
          ))}
        </nav>
        <div className="flex items-center gap-2 sm:gap-3 min-w-0 shrink-0">
          {user && <span className="hidden sm:block text-alfa-gray-500 truncate">{user}</span>}
          <ThemeToggle />
          <button
            onClick={onLogout}
            className="rounded-xl px-3 sm:px-4 h-10 font-medium bg-alfa-gray-100 hover:bg-alfa-gray-50 transition"
          >
            Выйти
          </button>
        </div>
      </div>
    </header>
  );
}
