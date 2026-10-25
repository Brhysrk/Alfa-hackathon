import { useEffect, useRef, useState } from 'react';
import { askAssistant } from '../api/assistant';

// Окно ИИ-ассистента. Обычно его показывает AssistantDock справа на экране.
// context: что передать ассистенту (см. api/assistant.js).
// suggestions: готовые вопросы-подсказки, они же чипы быстрых вопросов.
// onAnswer(answer): экран может отреагировать на ответ, например подсветить продукт.
// onClose: если передан, в шапке окна появляется кнопка «Закрыть».
export default function AssistantPanel({ title, subtitle, placeholder, suggestions = [], context, onAnswer, onClose }) {
  const [question, setQuestion] = useState('');
  // { from: 'user' | 'assistant', text, typed }: typed = ответ уже допечатан.
  const [messages, setMessages] = useState([]);
  const [loading, setLoading] = useState(false);
  // Подсказки после ответа: от бэка (answer.suggestions) или оставшиеся из списка экрана.
  const [followUps, setFollowUps] = useState(null);
  const listRef = useRef(null);

  const typing = messages.some((m) => m.from === 'assistant' && !m.typed);
  const busy = loading || typing;

  function scrollDown() {
    const list = listRef.current;
    if (list) list.scrollTop = list.scrollHeight;
  }

  // Новое сообщение всегда видно: прокручиваем переписку вниз.
  useEffect(scrollDown, [messages, loading]);

  async function ask(text) {
    const q = text.trim();
    if (!q || busy) return;
    setQuestion('');
    const history = messages;
    setMessages((m) => [...m, { from: 'user', text: q, typed: true }]);
    setLoading(true);
    try {
      const answer = await askAssistant(q, context, history);
      setMessages((m) => [...m, { from: 'assistant', text: answer.text, typed: false }]);
      const asked = new Set([...history.map((m) => m.text), q]);
      const next = answer.suggestions?.length ? answer.suggestions : suggestions;
      setFollowUps(next.filter((s) => !asked.has(s)).slice(0, 3));
      onAnswer?.(answer);
    } catch {
      setMessages((m) => [...m, { from: 'assistant', text: 'Не получилось ответить, попробуйте ещё раз.', typed: false }]);
    } finally {
      setLoading(false);
    }
  }

  function markTyped(index) {
    setMessages((list) => list.map((m, i) => (i === index ? { ...m, typed: true } : m)));
  }

  const chips = followUps ?? suggestions;

  return (
    <section className="flex h-full flex-col rounded-3xl bg-surface shadow-[0_8px_32px_rgba(11,31,53,0.16)]">
      <div className="flex items-start gap-3 border-b border-alfa-gray-100 p-5">
        <span className="relative h-10 w-10 shrink-0 rounded-full bg-alfa-red text-white flex items-center justify-center text-lg">
          ✦
          <span className="absolute -bottom-0.5 -right-0.5 h-3 w-3 rounded-full border-2 border-surface bg-green-500" />
        </span>
        <div className="min-w-0 flex-1">
          <h2 className="font-bold flex flex-wrap items-center gap-2">
            {title}
            <span className="rounded-full bg-alfa-gray-100 px-2 py-0.5 text-xs font-medium text-alfa-gray-500">ИИ</span>
          </h2>
          <p className="text-sm text-alfa-gray-500">{busy ? 'Печатает…' : subtitle}</p>
        </div>
        {onClose && (
          <button
            type="button"
            onClick={onClose}
            aria-label="Закрыть ассистента"
            className="-mr-1 -mt-1 h-9 w-9 shrink-0 rounded-full text-xl text-alfa-gray-500 hover:bg-alfa-gray-100 hover:text-ink transition"
          >
            ×
          </button>
        )}
      </div>

      <div ref={listRef} className="flex-1 min-h-0 overflow-y-auto p-5 space-y-2" aria-live="polite">
        {messages.length === 0 && (
          <p className="text-alfa-gray-500">Задайте вопрос своими словами или выберите готовый ниже.</p>
        )}
        {messages.map((m, i) => (
          <p
            key={i}
            className={`max-w-[85%] w-fit whitespace-pre-line rounded-2xl px-4 py-2 ${
              m.from === 'user' ? 'ml-auto bg-alfa-black text-white' : 'bg-alfa-gray-50'
            }`}
          >
            {m.typed ? m.text : <TypedText text={m.text} onTick={scrollDown} onDone={() => markTyped(i)} />}
          </p>
        ))}
        {loading && <TypingDots />}
      </div>

      <div className="border-t border-alfa-gray-100 p-5">
        {chips.length > 0 && !busy && (
          <div className="mb-3 flex flex-wrap gap-2">
            {chips.map((s) => (
              <button
                key={s}
                onClick={() => ask(s)}
                className="fade-up rounded-full border border-alfa-gray-100 px-4 py-1.5 text-sm text-left hover:bg-alfa-gray-50 hover:border-ink/20 transition"
              >
                {s}
              </button>
            ))}
          </div>
        )}

        <form
          onSubmit={(e) => {
            e.preventDefault();
            ask(question);
          }}
          className="flex gap-2"
        >
          <input
            value={question}
            onChange={(e) => setQuestion(e.target.value)}
            placeholder={placeholder}
            aria-label="Вопрос ассистенту"
            className="flex-1 min-w-0 rounded-2xl bg-alfa-gray-100 px-4 h-12 outline-none border-2 border-transparent focus:border-ink/60 focus:bg-surface transition"
          />
          <button
            type="submit"
            disabled={busy || !question.trim()}
            className="rounded-2xl bg-alfa-black text-white px-5 h-12 font-medium disabled:opacity-40"
          >
            Спросить
          </button>
        </form>
      </div>
    </section>
  );
}

// Ответ появляется по буквам. Длинный ответ печатается быстрее, чтобы не ждать дольше 2–3 секунд.
// Если в системе выключена анимация, текст показывается сразу.
function TypedText({ text, onTick, onDone }) {
  const [count, setCount] = useState(0);
  const done = useRef(onDone);
  const tick = useRef(onTick);

  useEffect(() => {
    done.current = onDone;
    tick.current = onTick;
  });

  useEffect(() => {
    if (window.matchMedia('(prefers-reduced-motion: reduce)').matches) {
      done.current();
      return;
    }
    const step = Math.max(1, Math.ceil(text.length / 120));
    let shown = 0;
    const timer = setInterval(() => {
      shown = Math.min(text.length, shown + step);
      setCount(shown);
      tick.current?.();
      if (shown >= text.length) {
        clearInterval(timer);
        done.current();
      }
    }, 18);
    return () => clearInterval(timer);
  }, [text]);

  return (
    <>
      {text.slice(0, count)}
      <span className="ml-0.5 inline-block h-4 w-0.5 translate-y-0.5 bg-ink/60 animate-pulse" aria-hidden="true" />
    </>
  );
}

function TypingDots() {
  return (
    <p className="flex w-fit gap-1 rounded-2xl bg-alfa-gray-50 px-4 py-3" aria-label="Ассистент печатает">
      {[0, 150, 300].map((delay) => (
        <span
          key={delay}
          style={{ animationDelay: `${delay}ms` }}
          className="h-2 w-2 rounded-full bg-alfa-gray-500 animate-bounce"
        />
      ))}
    </p>
  );
}
