import { useEffect, useState } from 'react';
import { isLoggedIn, logout, onUnauthorized } from './api/client';
import LoginPage from './pages/LoginPage';

export default function App() {
  const [user, setUser] = useState(isLoggedIn() ? 'demo' : null);

  // При любом ответе 401 возвращаемся на экран входа.
  useEffect(() => {
    onUnauthorized(() => setUser(null));
  }, []);

  if (!user) return <LoginPage onLogin={setUser} />;

  // Временная заглушка: здесь будет экран выбора продукта.
  return (
    <div className="min-h-screen flex flex-col items-center justify-center gap-4">
      <h1 className="text-2xl font-bold">Вы вошли как {user}</h1>
      <p className="text-alfa-gray-500">Следующий шаг: экран выбора продукта</p>
      <button
        onClick={() => {
          logout();
          setUser(null);
        }}
        className="rounded-2xl bg-alfa-gray-100 px-6 h-12 font-medium hover:bg-alfa-gray-50"
      >
        Выйти
      </button>
    </div>
  );
}
