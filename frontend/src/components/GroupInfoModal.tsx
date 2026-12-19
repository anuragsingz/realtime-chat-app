import { useState } from "react";
import { Camera, LogOut, Shield, Trash2, UserPlus, X } from "lucide-react";
import { useAuth } from "../context/AuthContext";
import { useToast } from "../context/ToastContext";
import { getErrorMessage } from "../services/api";
import { chatApi } from "../services/chatApi";
import type { Conversation, UserSummary } from "../types/chat";
import { Avatar } from "./Avatar";

interface Props {
  open: boolean;
  conversation: Conversation | null;
  onClose: () => void;
  onUpdated: (conv: Conversation | null) => void;
}

export function GroupInfoModal({ open, conversation, onClose, onUpdated }: Props) {
  const { user } = useAuth();
  const toast = useToast();
  const [name, setName] = useState(conversation?.name || "");
  const [desc, setDesc] = useState(conversation?.description || "");
  const [searchQ, setSearchQ] = useState("");
  const [candidates, setCandidates] = useState<UserSummary[]>([]);

  if (!open || !conversation || conversation.type !== "group" || !user) return null;

  const myPart = conversation.participants.find((p) => p.user.id === user.id);
  const isAdmin = myPart?.role === "admin";
  const existingIds = new Set(conversation.participants.map((p) => p.user.id));

  const saveDetails = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      const updated = await chatApi.updateGroup(conversation.id, {
        name: name.trim() || conversation.name || undefined,
        description: desc.trim() || null,
      });
      toast.success("Group details updated");
      onUpdated(updated);
    } catch (err) {
      toast.error(getErrorMessage(err));
    }
  };

  const handleAvatar = async (file?: File) => {
    if (!file) return;
    try {
      const updated = await chatApi.uploadGroupAvatar(conversation.id, file);
      toast.success("Group photo updated");
      onUpdated(updated);
    } catch (err) {
      toast.error(getErrorMessage(err));
    }
  };

  const handleSearch = async (q: string) => {
    setSearchQ(q);
    if (!q.trim()) {
      setCandidates([]);
      return;
    }
    try {
      const list = await chatApi.searchUsers(q);
      setCandidates(list.filter((u) => !existingIds.has(u.id)));
    } catch {
      // ignore
    }
  };

  const addUser = async (uid: number) => {
    try {
      const updated = await chatApi.addParticipants(conversation.id, [uid]);
      setCandidates((c) => c.filter((u) => u.id !== uid));
      toast.success("Member added");
      onUpdated(updated);
    } catch (err) {
      toast.error(getErrorMessage(err));
    }
  };

  const removeUser = async (uid: number) => {
    try {
      const updated = await chatApi.removeParticipant(conversation.id, uid);
      toast.success(uid === user.id ? "Left group" : "Member removed");
      onUpdated(uid === user.id ? null : updated);
      if (uid === user.id) onClose();
    } catch (err) {
      toast.error(getErrorMessage(err));
    }
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/60 p-4 backdrop-blur-sm"
      onClick={onClose}
    >
      <div
        className="max-h-[90vh] w-full max-w-md overflow-y-auto rounded-2xl border border-slate-200 bg-white p-5 shadow-2xl dark:border-slate-800 dark:bg-slate-900"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="mb-4 flex items-center justify-between">
          <h2 className="text-lg font-bold">Group Info</h2>
          <button onClick={onClose} className="rounded-lg p-1 text-slate-400 hover:bg-slate-100 dark:hover:bg-slate-800">
            <X className="h-5 w-5" />
          </button>
        </div>

        <div className="mb-4 flex items-center gap-3">
          <Avatar name={conversation.name || "Group"} src={conversation.avatar_url} size="lg" isGroup />
          <div className="min-w-0 flex-1">
            <p className="truncate font-bold">{conversation.name}</p>
            <p className="text-xs text-slate-500">{conversation.participants.length} participants</p>
            {isAdmin && (
              <label className="mt-1 inline-flex cursor-pointer items-center gap-1 text-xs font-semibold text-brand-500 hover:underline">
                <Camera className="h-3.5 w-3.5" /> Change group image
                <input
                  type="file"
                  accept="image/png,image/jpeg,image/webp,image/gif"
                  className="hidden"
                  onChange={(e) => handleAvatar(e.target.files?.[0])}
                />
              </label>
            )}
          </div>
        </div>

        {isAdmin && (
          <form onSubmit={saveDetails} className="mb-4 space-y-2 border-t border-slate-200 pt-4 dark:border-slate-800">
            <input
              type="text"
              className="input-field"
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder="Group name"
            />
            <input
              type="text"
              className="input-field"
              value={desc}
              onChange={(e) => setDesc(e.target.value)}
              placeholder="Description"
            />
            <button type="submit" className="btn-primary w-full py-2 text-xs">
              Save Group Details
            </button>
          </form>
        )}

        {isAdmin && (
          <div className="mb-4 border-t border-slate-200 pt-4 dark:border-slate-800">
            <p className="mb-2 text-xs font-semibold uppercase tracking-wide text-slate-500">
              Add Members
            </p>
            <input
              type="text"
              className="input-field mb-2"
              value={searchQ}
              onChange={(e) => handleSearch(e.target.value)}
              placeholder="Search users to add…"
            />
            <div className="space-y-1">
              {candidates.map((u) => (
                <div key={u.id} className="flex items-center justify-between rounded-xl px-2 py-1.5 hover:bg-slate-100 dark:hover:bg-slate-800">
                  <div className="flex items-center gap-2">
                    <Avatar name={u.display_name} src={u.avatar_url} size="sm" />
                    <span className="text-sm">{u.display_name}</span>
                  </div>
                  <button onClick={() => addUser(u.id)} className="text-xs font-semibold text-brand-500">
                    <UserPlus className="h-4 w-4" />
                  </button>
                </div>
              ))}
            </div>
          </div>
        )}

        <div className="border-t border-slate-200 pt-4 dark:border-slate-800">
          <p className="mb-2 text-xs font-semibold uppercase tracking-wide text-slate-500">
            Members
          </p>
          <div className="space-y-1.5">
            {conversation.participants.map((p) => (
              <div key={p.user.id} className="flex items-center justify-between rounded-xl px-2 py-1.5">
                <div className="flex items-center gap-2.5">
                  <Avatar name={p.user.display_name} src={p.user.avatar_url} online={p.user.is_online} size="sm" />
                  <div>
                    <p className="flex items-center gap-1.5 text-sm font-medium">
                      {p.user.display_name}
                      {p.role === "admin" && (
                        <span className="inline-flex items-center gap-0.5 rounded-full bg-brand-500/15 px-1.5 py-0.5 text-[10px] font-semibold text-brand-500">
                          <Shield className="h-2.5 w-2.5" /> Admin
                        </span>
                      )}
                    </p>
                    <p className="text-xs text-slate-500">@{p.user.username}</p>
                  </div>
                </div>
                {isAdmin && p.user.id !== user.id && (
                  <button
                    onClick={() => removeUser(p.user.id)}
                    className="rounded-lg p-1.5 text-slate-400 hover:bg-rose-500/10 hover:text-rose-500"
                    title="Remove member"
                  >
                    <Trash2 className="h-4 w-4" />
                  </button>
                )}
              </div>
            ))}
          </div>
        </div>

        <button
          onClick={() => removeUser(user.id)}
          className="mt-5 flex w-full items-center justify-center gap-2 rounded-xl border border-rose-500/30 py-2 text-xs font-semibold text-rose-500 hover:bg-rose-500/10"
        >
          <LogOut className="h-3.5 w-3.5" /> Leave Group
        </button>
      </div>
    </div>
  );
}
