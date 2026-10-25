import { useEffect, useState } from 'react';
import { getProducts, getRole, isLoggedIn, logout, onUnauthorized } from './api/client';
import AppHeader from './components/AppHeader';
import LoginPage from './pages/LoginPage';
import ProductsPage from './pages/ProductsPage';
import ApplicationForm from './pages/ApplicationForm';
import ApplicationStatus from './pages/ApplicationStatus';
import BankQueuePage from './pages/bank/BankQueuePage';
import BankApplicationPage from './pages/bank/BankApplicationPage';

export default function App() {
  const [user, setUser] = useState(isLoggedIn() ? 'demo' : null);
  // 'client' или 'bank': от неё зависит, какой кабинет показать.
  const [role, setRole] = useState(getRole());

  // При любом ответе 401 возвращаемся на экран входа.
  useEffect(() => {
    onUnauthorized(() => setUser(null));
  }, []);

  function handleLogin(name) {
    setUser(name);
    setRole(getRole());
  }

  function handleLogout() {
    logout();
    setUser(null);
    setRole(null);
  }

  if (!user) return <LoginPage onLogin={handleLogin} />;

  return (
    <div className="min-h-screen">
      <AppHeader user={user} subtitle={role === 'bank' ? 'Сотрудник банка' : null} onLogout={handleLogout} />
      {role === 'bank' ? <BankCabinet /> : <ClientCabinet />}
    </div>
  );
}

// Кабинет клиента: выбор продукта → форма заявки → статус.
// С экрана продуктов можно открыть и уже поданную заявку.
function ClientCabinet() {
  // Выбранный продукт и цель: { product, purpose }. Пока null, показываем каталог.
  const [selection, setSelection] = useState(null);
  // Открытая заявка. Когда она есть, показываем её статус.
  const [application, setApplication] = useState(null);
  // Справочник продуктов { id: product }, чтобы показывать названия вместо id.
  const [products, setProducts] = useState({});

  useEffect(() => {
    getProducts()
      .then((list) => setProducts(Object.fromEntries(list.map((p) => [p.id, p]))))
      .catch(() => {});
  }, []);

  function goToProducts() {
    setSelection(null);
    setApplication(null);
  }

  if (application) {
    return (
      <ApplicationStatus
        key={application.id}
        application={application}
        productName={products[application.product_id]?.name}
        product={products[application.product_id]}
        onBack={goToProducts}
      />
    );
  }
  if (selection) {
    return (
      <ApplicationForm
        product={selection.product}
        purpose={selection.purpose}
        onBack={goToProducts}
        onSubmitted={setApplication}
      />
    );
  }
  return <ProductsPage onSelect={(product, purpose) => setSelection({ product, purpose })} onOpen={setApplication} />;
}

// Кабинет сотрудника банка: очередь заявок → карточка заявки.
function BankCabinet() {
  const [openId, setOpenId] = useState(null);
  // Справочник продуктов { id: product }, чтобы показывать названия вместо id.
  const [products, setProducts] = useState({});

  useEffect(() => {
    getProducts()
      .then((list) => setProducts(Object.fromEntries(list.map((p) => [p.id, p]))))
      .catch(() => {});
  }, []);

  if (openId) return <BankApplicationPage id={openId} products={products} onBack={() => setOpenId(null)} />;
  return <BankQueuePage products={products} onOpen={setOpenId} />;
}
