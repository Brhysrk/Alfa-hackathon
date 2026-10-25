// Простой знак в духе Альфы: буква «А» с подчёркиванием в красном квадрате.
export default function AlfaLogo({ inverted = false }) {
  return (
    <div className="flex items-center gap-2 sm:gap-3">
      <div
        className={`h-11 w-11 rounded-xl flex flex-col items-center justify-center ${
          inverted ? 'bg-white text-alfa-red' : 'bg-alfa-red text-white'
        }`}
      >
        <span className="text-2xl font-bold leading-none">А</span>
        <span className={`mt-0.5 h-[3px] w-5 rounded ${inverted ? 'bg-alfa-red' : 'bg-white'}`} />
      </div>
      <span className={`text-base sm:text-xl font-bold leading-tight ${inverted ? 'text-white' : 'text-ink'}`}>
        Кредитный кабинет
      </span>
    </div>
  );
}
