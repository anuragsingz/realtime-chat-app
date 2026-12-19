const EMOJIS = [
  "😀", "😁", "😂", "🤣", "😊", "😍", "🥰", "😎",
  "🤔", "🙌", "👏", "👍", "👎", "🔥", "💯", "🎉",
  "❤️", "💜", "💙", "✨", "🚀", "✅", "⚡", "🙏",
  "😅", "😢", "😮", "🤝", "👀", "💡", "📌", "☕",
];

export function EmojiPicker({ onPick }: { onPick: (emoji: string) => void }) {
  return (
    <div className="absolute bottom-14 left-0 z-30 grid w-64 grid-cols-8 gap-1 rounded-2xl border border-slate-200 bg-white p-2.5 shadow-xl dark:border-slate-700 dark:bg-slate-900">
      {EMOJIS.map((emoji) => (
        <button
          key={emoji}
          type="button"
          onClick={() => onPick(emoji)}
          className="flex h-7 w-7 items-center justify-center rounded-lg text-lg transition hover:bg-slate-100 dark:hover:bg-slate-800"
        >
          {emoji}
        </button>
      ))}
    </div>
  );
}
