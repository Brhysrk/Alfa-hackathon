import { useEffect, useState } from 'react';
import { isLoggedIn, logout, onUnauthorized } from './api/client';
import AppHeader from './components/AppHeader';
import LoginPage from './pages/LoginPage';
import ProductsPage from './pages/ProductsPage';

export default function App() {
  const [user, setUser] = useState(isLoggedIn() ? 'demo' : null);
  // Выбранный продукт и цель: { product, purpose }. Пока null, показываем каталог.
  const [selection, setSelection] = useState(null);

  // При любом ответе 401 возвращаемся на экран входа.
  useEffect(() => {
    onUnauthorized(() => setUser(null));
  }, []);

  function handleLogout() {
    logout();
    setUser(null);
    setSelection(null);
  }

  if (!user) return <LoginPage onLogin={setUser} />;

  return (
    <div className="min-h-screen">
      <AppHeader user={user} onLogout={handleLogout} />
      {selection ? (
        // Временная заглушка: здесь будет форма заявки.
        <main className="mx-auto max-w-6xl px-4 py-10">
          <button onClick={() => setSelection(null)} className="text-alfa-gray-500 hover:text-alfa-black">
            ← Все продукты
          </button>
          <h1 className="mt-4 text-3xl font-bold">{selection.product.name}</h1>
          <p className="mt-2 text-alfa-gray-500">
            Следующий шаг: форма заявки{selection.purpose ? `, цель «${selection.purpose}»` : ''}
          </p>
        </main>
      ) : (
        <ProductsPage onSelect={(product, purpose) => setSelection({ product, purpose })} />
      )}
    </div>
  );
}
