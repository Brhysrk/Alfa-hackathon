import { cloneElement, useEffect, useState } from 'react';

const STORAGE_KEY = 'assistant-open';

// На широком экране окно ассистента открыто сразу, на телефоне только по кнопке.
// Выбор пользователя запоминаем, чтобы окно не открывалось заново на каждом экране.
function initialOpen() {
  try {
    const saved = localStorage.getItem(STORAGE_KEY);
    if (saved !== null) return saved === 'true';
  } catch {
    // localStorage недоступен, берём значение по ширине экрана
  }
  return window.matchMedia('(min-width: 1024px)').matches;
}

// Обёртка экрана с ассистентом: окно справа и круглая кнопка в правом нижнем углу.
// panel: элемент <AssistantPanel />, ему сюда же передаётся onClose.
// Окно не размонтируется при закрытии, поэтому переписка сохраняется.
export default function AssistantDock({ panel, children }) {
  const [open, setOpen] = useState(initialOpen);

  function toggle(value) {
    setOpen(value);
    try {
      localStorage.setItem(STORAGE_KEY, String(value));
    } catch {
      // не страшно, просто не запомним
    }
  }

  useEffect(() => {
    if (!open) return;
    const onKey = (e) => e.key === 'Escape' && toggle(false);
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [open]);

  if (!panel) return children;

  return (
    <>
      {/* На широком экране освобождаем место справа под окно ассистента */}
      <div className={`transition-[padding] ${open ? 'lg:pr-[400px] lg:pl-4' : ''}`}>{children}</div>

      {/* На телефоне и планшете окно перекрывает экран, клик по затемнению его закрывает */}
      {open && <div className="fixed inset-0 z-30 bg-black/40 lg:hidden" onClick={() => toggle(false)} aria-hidden="true" />}

      <div
        id="assistant-window"
        className={`fixed z-30 top-20 bottom-24 left-3 right-3 sm:left-auto sm:right-4 sm:w-[380px] ${open ? '' : 'hidden'}`}
      >
        {cloneElement(panel, { onClose: () => toggle(false) })}
      </div>

      <button
        type="button"
        onClick={() => toggle(!open)}
        aria-expanded={open}
        aria-controls="assistant-window"
        aria-label={open ? 'Свернуть ассистента' : 'Открыть ИИ-ассистента'}
        title={open ? 'Свернуть ассистента' : 'Спросить ассистента'}
        className="fixed z-30 bottom-6 right-4 sm:right-6 h-14 w-14 rounded-full bg-alfa-red text-white text-2xl shadow-[0_8px_24px_rgba(239,49,36,0.4)] transition hover:bg-alfa-red-dark hover:scale-105 flex items-center justify-center"
      >
        {open ? '×' : '✦'}
      </button>
    </>
  );
}
