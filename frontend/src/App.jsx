import { useEffect, useState } from 'react';
import { isLoggedIn, logout, onUnauthorized } from './api/client';
import { statusLabel } from './api/statuses';
import AppHeader from './components/AppHeader';
import LoginPage from './pages/LoginPage';
import ProductsPage from './pages/ProductsPage';
import ApplicationForm from './pages/ApplicationForm';

export default function App() {
  const [user, setUser] = useState(isLoggedIn() ? 'demo' : null);
  // Выбранный продукт и цель: { product, purpose }. Пока null, показываем каталог.
  const [selection, setSelection] = useState(null);
  // Отправленная заявка. Когда она есть, показываем её статус.
  const [application, setApplication] = useState(null);

  // При любом ответе 401 возвращаемся на экран входа.
  useEffect(() => {
    onUnauthorized(() => setUser(null));
  }, []);

  function goToProducts() {
    setSelection(null);
    setApplication(null);
  }

  function handleLogout() {
    logout();
    setUser(null);
    goToProducts();
  }

  if (!user) return <LoginPage onLogin={setUser} />;

  let page;
  if (application) {
    // Временная заглушка: здесь будет экран статуса заявки.
    page = (
      <main className="mx-auto max-w-6xl px-4 py-10">
        <h1 className="text-3xl font-bold">Заявка {application.id} отправлена</h1>
        <p className="mt-2 text-alfa-gray-500">
          Статус: {statusLabel(application.status)}. Следующий шаг: экран статуса заявки.
        </p>
        <button onClick={goToProducts} className="mt-6 rounded-2xl bg-alfa-gray-100 px-6 h-12 font-medium">
          К продуктам
        </button>
      </main>
    );
  } else if (selection) {
    page = (
      <ApplicationForm
        product={selection.product}
        purpose={selection.purpose}
        onBack={goToProducts}
        onSubmitted={setApplication}
      />
    );
  } else {
    page = <ProductsPage onSelect={(product, purpose) => setSelection({ product, purpose })} />;
  }

  return (
    <div className="min-h-screen">
      <AppHeader user={user} onLogout={handleLogout} />
      {page}
    </div>
  );
}
