import { useState } from 'react';
import { askAssistant } from '../api/assistant';

// Блок ИИ-ассистента. Встраивается в экран и знает его контекст.
// context: что передать ассистенту (см. api/assistant.js).
// suggestions: готовые вопросы-подсказки.
// onAnswer(answer): экран может отреагировать на ответ, например подсветить продукт.
export default function AssistantPanel({ title, subtitle, placeholder, suggestions = [], context, onAnswer }) {
  const [question, setQuestion] = useState('');
  const [messages, setMessages] = useState([]);
  const [loading, setLoading] = useState(false);

  async function ask(text) {
    const q = text.trim();
    if (!q || loading) return;
    setQuestion('');
    const history = messages;
    setMessages((m) => [...m, { from: 'user', text: q }]);
    setLoading(true);
    try {
      const answer = await askAssistant(q, context, history);
      setMessages((m) => [...m, { from: 'assistant', text: answer.text }]);
      onAnswer?.(answer);
    } catch {
      setMessages((m) => [...m, { from: 'assistant', text: 'Не получилось ответить, попробуйте ещё раз.' }]);
    } finally {
      setLoading(false);
    }
  }

  return (
    <section className="rounded-3xl bg-surface p-6">
      <div className="flex items-start gap-3">
        <span className="h-10 w-10 shrink-0 rounded-full bg-alfa-black text-white flex items-center justify-center text-lg">
          ✦
        </span>
        <div className="min-w-0">
          <h2 className="font-bold flex flex-wrap items-center gap-2">
            {title}
            <span className="rounded-full bg-alfa-gray-100 px-2 py-0.5 text-xs font-medium text-alfa-gray-500">ИИ</span>
          </h2>
          {subtitle && <p className="text-sm text-alfa-gray-500">{subtitle}</p>}
        </div>
      </div>

      {messages.length > 0 && (
        <div className="mt-4 space-y-2" aria-live="polite">
          {messages.map((m, i) => (
            <p
              key={i}
              className={`max-w-[85%] rounded-2xl px-4 py-2 ${
                m.from === 'user' ? 'ml-auto bg-alfa-black text-white' : 'bg-alfa-gray-50'
              }`}
            >
              {m.text}
            </p>
          ))}
          {loading && <p className="w-16 rounded-2xl bg-alfa-gray-50 px-4 py-2 text-alfa-gray-500 animate-pulse">…</p>}
        </div>
      )}

      {messages.length === 0 && suggestions.length > 0 && (
        <div className="mt-4 flex flex-wrap gap-2">
          {suggestions.map((s) => (
            <button
              key={s}
              onClick={() => ask(s)}
              className="rounded-full border border-alfa-gray-100 px-4 h-9 text-sm hover:bg-alfa-gray-50 transition"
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
        className="mt-4 flex gap-2"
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
          disabled={loading || !question.trim()}
          className="rounded-2xl bg-alfa-black text-white px-5 h-12 font-medium disabled:opacity-40"
        >
          Спросить
        </button>
      </form>
    </section>
  );
}
