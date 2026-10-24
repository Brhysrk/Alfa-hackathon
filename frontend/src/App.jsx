import { useEffect, useState } from 'react';
import { getMe, getProducts, isLoggedIn, logout, onUnauthorized } from './api/client';
import { match, navigate, useRoute } from './router';
import AppHeader from './components/AppHeader';
import MockBanner from './components/MockBanner';
import LoginPage from './pages/LoginPage';
import ProductsPage from './pages/ProductsPage';
import ApplicationsPage from './pages/ApplicationsPage';
import ApplicationPage from './pages/ApplicationPage';
import ApplyPage from './pages/ApplyPage';
import BankQueuePage from './pages/bank/BankQueuePage';
import BankApplicationPage from './pages/bank/BankApplicationPage';

// Сессия: loading (проверяем сохранённый токен), anonymous (нужен вход), ready (me из GET /me) или
// error (токен не проверить: сеть или сервер недоступны, токен сохранён, можно повторить).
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
      .catch((e) => {
        if (!alive) return;
        // 401 уже сбросил токен и вернул на вход. Сетевая ошибка и 5xx токен не отзывают: рабочая сессия не теряется.
        if (e.status === 401) setSession({ state: 'anonymous' });
        else setSession({ state: 'error', message: e.message });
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
    return (
      <div className="min-h-screen">
        <MockBanner />
        <div className="min-h-[60vh] flex items-center justify-center text-alfa-gray-500">Загружаем кабинет…</div>
      </div>
    );
  }
  if (session.state === 'error') {
    return (
      <div className="min-h-screen">
        <MockBanner />
        <main className="mx-auto max-w-md px-4 py-20 text-center">
          <h1 className="text-2xl font-bold">Не удалось открыть кабинет</h1>
          <p role="alert" className="mt-3 text-alfa-gray-500">{session.message}</p>
          <p className="mt-1 text-sm text-alfa-gray-500">Вы остаётесь в системе: повторите попытку, когда связь восстановится.</p>
          <div className="mt-6 flex justify-center gap-3">
            <button onClick={() => setSession({ state: 'loading' })} className="rounded-2xl bg-alfa-red text-white font-semibold px-6 h-12 hover:bg-alfa-red-dark">
              Повторить
            </button>
            <button onClick={handleLogout} className="rounded-2xl bg-alfa-gray-100 font-semibold px-6 h-12 hover:bg-alfa-gray-50">
              Выйти
            </button>
          </div>
        </main>
      </div>
    );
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
      <MockBanner />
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
  if (application) return <ApplicationPage key={application.id} id={application.id} me={me} />;
  if (route.path === '/products') {
    return <ProductsPage company={me.company} lastRequest={me.last_request} onSelect={(product, purpose) => openForm(product, purpose)} />;
  }
  if (apply) return <ApplyPage key={`${apply.productId}:${route.query.get('draft') ?? ''}`} productId={apply.productId} query={route.query} me={me} />;
  return <NotFound to="/applications" />;
}

function openForm(product, purpose) {
  navigate(`/apply/${encodeURIComponent(product.id)}${purpose ? `?purpose=${encodeURIComponent(purpose)}` : ''}`);
}

// Кабинет сотрудника банка: очередь заявок → карточка заявки.
function BankCabinet({ route }) {
  // Справочник продуктов { id: product }: названия вместо id и условия продукта для решений. Пока он не загружен
  // (или не загрузился), карточка не даёт принять решение со ставкой: иначе уйдёт ставка 0.
  const [catalog, setCatalog] = useState({ state: 'loading', products: {}, error: '' });
  const card = match(route.path, '/bank/:id');

  function applyCatalog(list) {
    setCatalog({ state: 'ready', products: Object.fromEntries(list.map((p) => [p.id, p])), error: '' });
  }

  useEffect(() => {
    let alive = true;
    getProducts()
      .then((list) => alive && applyCatalog(list))
      .catch((e) => alive && setCatalog({ state: 'error', products: {}, error: e.message }));
    return () => {
      alive = false;
    };
  }, []);

  function reloadCatalog() {
    setCatalog({ state: 'loading', products: {}, error: '' });
    getProducts()
      .then(applyCatalog)
      .catch((e) => setCatalog({ state: 'error', products: {}, error: e.message }));
  }

  if (card) {
    return <BankApplicationPage key={card.id} id={card.id} catalog={catalog} onReloadCatalog={reloadCatalog} onBack={() => navigate('/bank')} />;
  }
  if (route.path === '/' || route.path === '/bank') {
    return <BankQueuePage products={catalog.products} onOpen={(id) => navigate(`/bank/${encodeURIComponent(id)}`)} />;
  }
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
