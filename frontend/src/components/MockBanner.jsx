import { USE_MOCKS } from '../api/client';

// Постоянная плашка в режиме заглушек (VITE_USE_MOCKS=true). Заглушки не пересчитывают политику банка:
// решения записаны с настоящего backend для типовых заявок, а проверки сотрудника упрощены.
// Образ Docker собирается с VITE_USE_MOCKS=false, поэтому на проверке плашки нет.
export default function MockBanner() {
  if (!USE_MOCKS) return null;
  return (
    <div role="status" className="bg-amber-100 text-amber-900 dark:bg-amber-500/20 dark:text-amber-200 text-center text-sm font-medium px-4 py-2">
      Режим заглушек: данные и решения имитируются
    </div>
  );
}
