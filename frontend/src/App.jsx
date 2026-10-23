import { useEffect, useState } from 'react';
import { getMe, getProducts, isLoggedIn, logout, onUnauthorized } from './api/client';
import { match, navigate, useRoute } from './router';
import AppHeader from './components/AppHeader';
import LoginPage from './pages/LoginPage';
import ProductsPage from './pages/ProductsPage';
import ApplicationsPage from './pages/ApplicationsPage';
import ApplicationPage from './pages/ApplicationPage';
import ApplyPage from './pages/ApplyPage';
import BankQueuePage from './pages/bank/BankQueuePage';
import BankApplicationPage from './pages/bank/BankApplicationPage';

// Сессия: loading (проверяем сохранённый токен), anonymous (нужен вход) или ready (me из GET /me).
export default function App() {
  const [session, setSession] = useState({ state: isLoggedIn() ? 'loading' : 'anonymous' });
  const [notice, setNotice] = useState('');
  const route = useRoute();

  // При любом ответе 401 возвращаемся на экран входа.
  useEffect(() => {
    onUnauthorized(() => setSession({ state: 'anonymous' }));
  }, []);

  // После обновления страницы токен остаётся в sessionStorage: подтверждаем его запросом /me.
  useEffect(() => {
    if (session.state !== 'loading') return;
    let alive = true;
    getMe()
      .then((me) => alive && setSession({ state: 'ready', me }))
      .catch(() => {
        logout();
        if (alive) setSession({ state: 'anonymous' });
      });
    return () => {
      alive = false;
    };
  }, [session.state]);

  async function handleLogin() {
    setNotice('');
    try {
      setSession({ state: 'ready', me: await getMe() });
      navigate('/', { replace: true });
    } catch (e) {
      logout();
      setNotice(e.message);
      setSession({ state: 'anonymous' });
    }
  }

  function handleLogout() {
    logout();
    setSession({ state: 'anonymous' });
    navigate('/', { replace: true });
  }

  if (session.state === 'loading') {
    return <div className="min-h-screen flex items-center justify-center text-alfa-gray-500">Загружаем кабинет…</div>;
  }
  if (session.state === 'anonymous') return <LoginPage onLogin={handleLogin} notice={notice} />;

  const { me } = session;
  const bank = me.role === 'bank';
  const links = bank
    ? [{ label: 'Очередь заявок', path: '/bank', active: route.path.startsWith('/bank') || route.path === '/' }]
    : [
        { label: 'Мои заявки', path: '/applications', active: route.path.startsWith('/applications') || route.path === '/' },
        { label: 'Новый кредит', path: '/products', active: route.path.startsWith('/products') || route.path.startsWith('/apply') },
      ];

  return (
    <div className="min-h-screen">
      <AppHeader
        user={bank ? me.login : me.company?.name}
        subtitle={bank ? 'Сотрудник банка' : null}
        links={links}
        onLogout={handleLogout}
      />
      {bank ? <BankCabinet route={route} /> : <ClientCabinet me={me} route={route} />}
    </div>
  );
}

// Кабинет клиента: мои заявки, каталог с лимитами, форма заявки и экран статуса.
function ClientCabinet({ me, route }) {
  const application = match(route.path, '/applications/:id');
  const apply = match(route.path, '/apply/:productId');

  if (route.path === '/') return <Redirect to="/applications" />;
  if (route.path === '/applications') return <ApplicationsPage company={me.company} />;
  if (application) return <ApplicationPage key={application.id} id={application.id} />;
  if (route.path === '/products') {
    return <ProductsPage company={me.company} lastRequest={me.last_request} onSelect={(product, purpose) => openForm(product, purpose)} />;
  }
  if (apply) return <ApplyPage key={apply.productId} productId={apply.productId} purpose={route.query.get('purpose')} me={me} />;
  return <NotFound to="/applications" />;
}

function openForm(product, purpose) {
  navigate(`/apply/${encodeURIComponent(product.id)}${purpose ? `?purpose=${encodeURIComponent(purpose)}` : ''}`);
}

// Кабинет сотрудника банка: очередь заявок → карточка заявки.
function BankCabinet({ route }) {
  // Справочник продуктов { id: product }, чтобы показывать названия вместо id.
  const [products, setProducts] = useState({});
  const card = match(route.path, '/bank/:id');

  useEffect(() => {
    getProducts()
      .then((list) => setProducts(Object.fromEntries(list.map((p) => [p.id, p]))))
      .catch(() => {});
  }, []);

  if (card) return <BankApplicationPage key={card.id} id={card.id} products={products} onBack={() => navigate('/bank')} />;
  if (route.path === '/' || route.path === '/bank') return <BankQueuePage products={products} onOpen={(id) => navigate(`/bank/${encodeURIComponent(id)}`)} />;
  return <NotFound to="/bank" />;
}

function Redirect({ to }) {
  useEffect(() => navigate(to, { replace: true }), [to]);
  return null;
}

function NotFound({ to }) {
  return (
    <main className="mx-auto max-w-6xl px-4 py-10">
      <h1 className="text-3xl font-bold">Страница не найдена</h1>
      <a href={`#${to}`} className="mt-4 inline-block text-alfa-red-dark underline">
        Вернуться в кабинет
      </a>
    </main>
  );
}
