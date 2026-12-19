import { initials } from "../utils/format";

interface AvatarProps {
  name: string;
  src?: string | null;
  online?: boolean;
  size?: "sm" | "md" | "lg";
  isGroup?: boolean;
}

export function Avatar({ name, src, online, size = "md", isGroup }: AvatarProps) {
  const dims =
    size === "sm" ? "h-8 w-8 text-xs" : size === "lg" ? "h-12 w-12 text-base" : "h-10 w-10 text-sm";

  return (
    <div className={`relative shrink-0 ${dims}`}>
      {src ? (
        <img
          src={src}
          alt={name}
          className={`${dims} rounded-full object-cover ring-1 ring-slate-200 dark:ring-slate-700`}
        />
      ) : (
        <div
          className={`${dims} flex items-center justify-center rounded-full font-bold text-white ${
            isGroup
              ? "bg-gradient-to-br from-emerald-500 to-teal-600"
              : "bg-gradient-to-br from-brand-500 to-violet-600"
          }`}
        >
          {initials(name || "?")}
        </div>
      )}
      {typeof online === "boolean" && !isGroup && (
        <span
          className={`absolute bottom-0 right-0 h-2.5 w-2.5 rounded-full ring-2 ring-white dark:ring-slate-900 ${
            online ? "bg-emerald-500" : "bg-slate-400"
          }`}
        />
      )}
    </div>
  );
}
