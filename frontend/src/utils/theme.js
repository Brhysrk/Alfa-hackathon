// Тема оформления: 'light' или 'dark'. Выбор хранится в localStorage,
// а если его нет, берётся тема системы. Класс dark ставится на <html>.
// Тот же код в коротком виде стоит в index.html, чтобы страница не мигала светлой при загрузке.

const KEY = 'theme';

export function getTheme() {
  return document.documentElement.classList.contains('dark') ? 'dark' : 'light';
}

export function setTheme(theme) {
  document.documentElement.classList.toggle('dark', theme === 'dark');
  try {
    localStorage.setItem(KEY, theme);
  } catch {
    // localStorage недоступен: тема просто не запомнится
  }
}
