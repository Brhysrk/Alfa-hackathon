import { useEffect, useState } from 'react';
import { isLoggedIn, logout, onUnauthorized } from './api/client';
import AppHeader from './components/AppHeader';
import LoginPage from './pages/LoginPage';
import ProductsPage from './pages/ProductsPage';
import ApplicationForm from './pages/ApplicationForm';
import ApplicationStatus from './pages/ApplicationStatus';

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
    page = (
      <ApplicationStatus application={application} productName={selection?.product.name} onBack={goToProducts} />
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
