import { useEffect, useState } from "react";
import { Check, Search, Users, X } from "lucide-react";
import { getErrorMessage } from "../services/api";
import { chatApi } from "../services/chatApi";
import type { Conversation, UserSummary } from "../types/chat";
import { Avatar } from "./Avatar";
import { useToast } from "../context/ToastContext";

interface Props {
  open: boolean;
  onClose: () => void;
  onCreated: (conv: Conversation) => void;
}

export function NewChatModal({ open, onClose, onCreated }: Props) {
  const toast = useToast();
  const [mode, setMode] = useState<"direct" | "group">("direct");
  const [query, setQuery] = useState("");
  const [users, setUsers] = useState<UserSummary[]>([]);
  const [selected, setSelected] = useState<number[]>([]);
  const [groupName, setGroupName] = useState("");
  const [groupDesc, setGroupDesc] = useState("");
  const [submitting, setSubmitting] = useState(false);

  useEffect(() => {
    if (!open) return;
    const timer = setTimeout(async () => {
      try {
        setUsers(await chatApi.searchUsers(query));
      } catch (err) {
        toast.error(getErrorMessage(err));
      }
    }, 200);
    return () => clearTimeout(timer);
  }, [open, query]);

  if (!open) return null;

  const toggleSelect = (id: number) => {
    setSelected((prev) => (prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]));
  };

  const startDirect = async (userId: number) => {
    setSubmitting(true);
    try {
      const conv = await chatApi.createDirect(userId);
      onCreated(conv);
      onClose();
    } catch (err) {
      toast.error(getErrorMessage(err));
    } finally {
      setSubmitting(false);
    }
  };

  const createGroup = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!groupName.trim()) return;
    setSubmitting(true);
    try {
      const conv = await chatApi.createGroup({
        name: groupName.trim(),
        description: groupDesc.trim() || undefined,
        member_ids: selected,
      });
      toast.success(`Created group "${conv.name}"`);
      setGroupName("");
      setGroupDesc("");
      setSelected([]);
      onCreated(conv);
      onClose();
    } catch (err) {
      toast.error(getErrorMessage(err));
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/60 p-4 backdrop-blur-sm"
      onClick={onClose}
    >
      <div
        className="w-full max-w-md rounded-2xl border border-slate-200 bg-white p-5 shadow-2xl dark:border-slate-800 dark:bg-slate-900"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="mb-4 flex items-center justify-between">
          <h2 className="text-lg font-bold">New Conversation</h2>
          <button onClick={onClose} className="rounded-lg p-1 text-slate-400 hover:bg-slate-100 dark:hover:bg-slate-800">
            <X className="h-5 w-5" />
          </button>
        </div>

        <div className="mb-4 grid grid-cols-2 gap-1 rounded-xl bg-slate-100 p-1 dark:bg-slate-800">
          {(["direct", "group"] as const).map((m) => (
            <button
              key={m}
              type="button"
              onClick={() => setMode(m)}
              className={`rounded-lg py-1.5 text-xs font-semibold capitalize transition ${
                mode === m
                  ? "bg-white text-slate-900 shadow-sm dark:bg-slate-900 dark:text-white"
                  : "text-slate-500 dark:text-slate-400"
              }`}
            >
              {m === "direct" ? "Direct Message" : "Group Chat"}
            </button>
          ))}
        </div>

        {mode === "group" && (
          <form onSubmit={createGroup} className="mb-3 space-y-2.5">
            <input
              type="text"
              required
              minLength={2}
              placeholder="Group name (e.g. Backend Team)"
              value={groupName}
              onChange={(e) => setGroupName(e.target.value)}
              className="input-field"
            />
            <input
              type="text"
              placeholder="Short description (optional)"
              value={groupDesc}
              onChange={(e) => setGroupDesc(e.target.value)}
              className="input-field"
            />
            <button type="submit" disabled={submitting} className="btn-primary w-full">
              <Users className="h-4 w-4" />
              Create Group ({selected.length} selected)
            </button>
          </form>
        )}

        <div className="relative mb-3">
          <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />
          <input
            type="text"
            placeholder="Search users by name or username…"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            className="input-field pl-9"
          />
        </div>

        <div className="max-h-60 space-y-1 overflow-y-auto">
          {users.length === 0 ? (
            <p className="py-6 text-center text-xs text-slate-500">
              No other users found. Register another user in a second browser tab to chat!
            </p>
          ) : (
            users.map((u) => {
              const isSel = selected.includes(u.id);
              return (
                <button
                  key={u.id}
                  type="button"
                  disabled={submitting}
                  onClick={() => (mode === "direct" ? startDirect(u.id) : toggleSelect(u.id))}
                  className={`flex w-full items-center justify-between rounded-xl px-3 py-2 text-left transition ${
                    isSel
                      ? "bg-brand-50 dark:bg-brand-500/15"
                      : "hover:bg-slate-100 dark:hover:bg-slate-800"
                  }`}
                >
                  <div className="flex items-center gap-3">
                    <Avatar name={u.display_name} src={u.avatar_url} online={u.is_online} size="sm" />
                    <div>
                      <p className="text-sm font-semibold">{u.display_name}</p>
                      <p className="text-xs text-slate-500">@{u.username}</p>
                    </div>
                  </div>
                  {mode === "group" && isSel && <Check className="h-4 w-4 text-brand-600" />}
                </button>
              );
            })
          )}
        </div>
      </div>
    </div>
  );
}
