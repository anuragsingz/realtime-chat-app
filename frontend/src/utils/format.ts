import type { Conversation, UserSummary } from "../types/chat";

export function getOtherUser(conv: Conversation, myId: number): UserSummary | undefined {
  if (conv.type !== "direct") return undefined;
  return conv.participants.find((p) => p.user.id !== myId)?.user;
}

export function getConversationTitle(conv: Conversation, myId: number): string {
  if (conv.type === "group") return conv.name || "Group Chat";
  return getOtherUser(conv, myId)?.display_name || "Direct Message";
}

export function getConversationAvatar(conv: Conversation, myId: number): string | null | undefined {
  if (conv.type === "group") return conv.avatar_url;
  return getOtherUser(conv, myId)?.avatar_url;
}

export function formatShortTime(iso?: string | null): string {
  if (!iso) return "";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "";
  const now = new Date();
  if (d.toDateString() === now.toDateString()) {
    return d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
  }
  return d.toLocaleDateString([], { month: "short", day: "numeric" });
}

export function formatLastSeen(iso?: string | null): string {
  if (!iso) return "Offline";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "Offline";
  return `Last seen ${d.toLocaleString([], {
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  })}`;
}

export function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

export function initials(name: string): string {
  return name
    .split(/\s+/)
    .slice(0, 2)
    .map((s) => s[0]?.toUpperCase() || "")
    .join("");
}
