import { useCallback, useEffect, useRef, useState } from "react";
import {
  ArrowLeft,
  Check,
  CheckCheck,
  Download,
  FileText,
  LogOut,
  MessageSquarePlus,
  Moon,
  Paperclip,
  Pencil,
  Phone,
  Reply,
  Search,
  Send,
  Settings,
  Smile,
  Sun,
  Trash2,
  Users,
  Video,
  X,
} from "lucide-react";
import { Avatar } from "../components/Avatar";
import { CallModal } from "../components/CallModal";
import { EmojiPicker } from "../components/EmojiPicker";
import { GroupInfoModal } from "../components/GroupInfoModal";
import { InstallButton } from "../components/InstallButton";
import { NewChatModal } from "../components/NewChatModal";
import { ProfileModal } from "../components/ProfileModal";
import { useAuth } from "../context/AuthContext";
import { useTheme } from "../context/ThemeContext";
import { useToast } from "../context/ToastContext";
import { useChatWebSocket } from "../hooks/useChatWebSocket";
import { useWebRTCCall } from "../hooks/useWebRTCCall";
import { getErrorMessage } from "../services/api";
import { chatApi } from "../services/chatApi";
import type { Attachment, Conversation, Message, WsEnvelope } from "../types/chat";
import {
  formatBytes,
  formatLastSeen,
  formatShortTime,
  getConversationAvatar,
  getConversationTitle,
  getOtherUser,
} from "../utils/format";

export function ChatPage() {
  const { user, logout } = useAuth();
  const { isDark, toggle } = useTheme();
  const toast = useToast();

  const [conversations, setConversations] = useState<Conversation[]>([]);
  const [activeId, setActiveId] = useState<number | null>(null);
  const [messages, setMessages] = useState<Message[]>([]);
  const [hasMore, setHasMore] = useState(false);
  const [nextCursor, setNextCursor] = useState<number | null>(null);
  const [loadingConvs, setLoadingConvs] = useState(true);
  const [loadingMsgs, setLoadingMsgs] = useState(false);

  const [convSearch, setConvSearch] = useState("");
  const [msgSearchOpen, setMsgSearchOpen] = useState(false);
  const [msgSearchQ, setMsgSearchQ] = useState("");
  const [searchResults, setSearchResults] = useState<Message[]>([]);

  const [draft, setDraft] = useState("");
  const [pendingAttachments, setPendingAttachments] = useState<Attachment[]>([]);
  const [replyTo, setReplyTo] = useState<Message | null>(null);
  const [editingMsg, setEditingMsg] = useState<Message | null>(null);
  const [emojiOpen, setEmojiOpen] = useState(false);
  const [uploading, setUploading] = useState(false);

  const [typingMap, setTypingMap] = useState<Record<number, number[]>>({});
  const [newChatOpen, setNewChatOpen] = useState(false);
  const [groupInfoOpen, setGroupInfoOpen] = useState(false);
  const [profileOpen, setProfileOpen] = useState(false);

  const activeIdRef = useRef<number | null>(null);
  const messagesEndRef = useRef<HTMLDivElement | null>(null);
  const typingTimerRef = useRef<number | undefined>(undefined);
  const isTypingRef = useRef(false);

  activeIdRef.current = activeId;

  const activeConv = conversations.find((c) => c.id === activeId) || null;

  const loadConversations = useCallback(async () => {
    try {
      const list = await chatApi.listConversations();
      setConversations(list);
    } catch (err) {
      toast.error(getErrorMessage(err));
    } finally {
      setLoadingConvs(false);
    }
  }, [toast]);

  useEffect(() => {
    loadConversations();
  }, [loadConversations]);

  const loadMessages = useCallback(
    async (convId: number, before?: number) => {
      setLoadingMsgs(true);
      try {
        const page = await chatApi.listMessages(convId, before, 40);
        if (before) {
          setMessages((prev) => [...page.items, ...prev]);
        } else {
          setMessages(page.items);
          setTimeout(() => messagesEndRef.current?.scrollIntoView({ behavior: "auto" }), 30);
          // Mark latest message read
          const last = page.items[page.items.length - 1];
          if (last) {
            chatApi.markRead(convId, last.id).catch(() => {});
            setConversations((prev) =>
              prev.map((c) => (c.id === convId ? { ...c, unread_count: 0 } : c))
            );
          }
        }
        setHasMore(page.has_more);
        setNextCursor(page.next_cursor ?? null);
      } catch (err) {
        toast.error(getErrorMessage(err));
      } finally {
        setLoadingMsgs(false);
      }
    },
    [toast]
  );

  useEffect(() => {
    if (activeId !== null) {
      loadMessages(activeId);
      setReplyTo(null);
      setEditingMsg(null);
      setMsgSearchOpen(false);
      setSearchResults([]);
    } else {
      setMessages([]);
    }
  }, [activeId, loadMessages]);

  const wsSendRef = useRef<(event: string, data: Record<string, unknown>) => boolean>(() => false);
  const callSignalRef = useRef<(env: WsEnvelope) => Promise<void> | void>(() => {});

  const {
    call: activeCall,
    localStream,
    remoteStream,
    startCall,
    acceptCall,
    rejectCall,
    endCall,
    toggleMute,
    toggleCamera,
    handleCallSignal,
  } = useWebRTCCall({
    sendWs: (event, data) => wsSendRef.current(event, data),
    onError: (msg) => toast.error(msg),
    onInfo: (msg) => toast.success(msg),
  });
  callSignalRef.current = handleCallSignal;

  const handleWsEvent = useCallback(
    (env: WsEnvelope) => {
      const { event, data } = env;

      if (event.startsWith("call.")) {
        void callSignalRef.current(env);
        return;
      }

      if (event === "message.new") {
        const msg = data as unknown as Message;
        const isCurrent = msg.conversation_id === activeIdRef.current;

        if (isCurrent) {
          setMessages((prev) => {
            if (prev.some((m) => m.id === msg.id)) return prev;
            return [...prev, msg];
          });
          setTimeout(() => messagesEndRef.current?.scrollIntoView({ behavior: "smooth" }), 40);
          if (msg.sender?.id !== user?.id) {
            wsSendRef.current("receipt.delivered", { message_id: msg.id });
            wsSendRef.current("receipt.read", {
              conversation_id: msg.conversation_id,
              last_read_message_id: msg.id,
            });
          }
        } else if (msg.sender?.id !== user?.id) {
          wsSendRef.current("receipt.delivered", { message_id: msg.id });
        }

        setConversations((prev) => {
          const exists = prev.some((c) => c.id === msg.conversation_id);
          if (!exists) {
            loadConversations();
            return prev;
          }
          const updated = prev.map((c) => {
            if (c.id !== msg.conversation_id) return c;
            return {
              ...c,
              last_message: msg,
              updated_at: msg.created_at,
              unread_count:
                isCurrent || msg.sender?.id === user?.id ? c.unread_count : c.unread_count + 1,
            };
          });
          return [...updated].sort(
            (a, b) => new Date(b.updated_at).getTime() - new Date(a.updated_at).getTime()
          );
        });
      } else if (event === "message.updated" || event === "message.deleted") {
        const msg = data as unknown as Message;
        setMessages((prev) => prev.map((m) => (m.id === msg.id ? msg : m)));
        setConversations((prev) =>
          prev.map((c) => (c.last_message?.id === msg.id ? { ...c, last_message: msg } : c))
        );
      } else if (event === "receipt.delivered") {
        const msgId = Number(data.message_id);
        setMessages((prev) =>
          prev.map((m) => (m.id === msgId && m.status === "sent" ? { ...m, status: "delivered" } : m))
        );
      } else if (event === "receipt.read") {
        const ids = (data.message_ids as number[]) || [];
        const idSet = new Set(ids);
        setMessages((prev) =>
          prev.map((m) => (idSet.has(m.id) ? { ...m, status: "read" } : m))
        );
      } else if (event === "typing.start" || event === "typing.stop") {
        const convId = Number(data.conversation_id);
        const uid = Number(data.user_id);
        setTypingMap((prev) => {
          const list = new Set(prev[convId] || []);
          if (event === "typing.start") list.add(uid);
          else list.delete(uid);
          return { ...prev, [convId]: Array.from(list) };
        });
      } else if (event === "presence.update") {
        const uid = Number(data.user_id);
        const isOnline = Boolean(data.is_online);
        const lastSeen = (data.last_seen_at as string | null) ?? null;
        setConversations((prev) =>
          prev.map((c) => ({
            ...c,
            participants: c.participants.map((p) =>
              p.user.id === uid
                ? { ...p, user: { ...p.user, is_online: isOnline, last_seen_at: lastSeen } }
                : p
            ),
          }))
        );
      } else if (event === "conversation.updated") {
        loadConversations();
      } else if (event === "error") {
        toast.error(String(data.message || "WebSocket error"));
      }
    },
    [user?.id, loadConversations, toast]
  );

  const { status: wsStatus, send: wsSend } = useChatWebSocket(Boolean(user), handleWsEvent);
  wsSendRef.current = wsSend;

  const handleTyping = (value: string) => {
    setDraft(value);
    if (!activeId) return;
    if (!isTypingRef.current && value.trim()) {
      isTypingRef.current = true;
      wsSend("typing.start", { conversation_id: activeId });
    }
    window.clearTimeout(typingTimerRef.current);
    typingTimerRef.current = window.setTimeout(() => {
      if (isTypingRef.current && activeId) {
        isTypingRef.current = false;
        wsSend("typing.stop", { conversation_id: activeId });
      }
    }, 1500);
  };

  const handleFileUpload = async (file?: File) => {
    if (!file) return;
    setUploading(true);
    try {
      const att = await chatApi.uploadAttachment(file);
      setPendingAttachments((prev) => [...prev, att]);
      toast.success(`Attached ${att.original_name}`);
    } catch (err) {
      toast.error(getErrorMessage(err));
    } finally {
      setUploading(false);
    }
  };

  const handleSend = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeId) return;
    const text = draft.trim();
    if (!text && pendingAttachments.length === 0) return;

    if (editingMsg) {
      try {
        await chatApi.editMessage(editingMsg.id, text);
        setEditingMsg(null);
        setDraft("");
      } catch (err) {
        toast.error(getErrorMessage(err));
      }
      return;
    }

    const payload = {
      conversation_id: activeId,
      content: text,
      reply_to_id: replyTo?.id ?? null,
      attachment_ids: pendingAttachments.map((a) => a.id),
      client_temp_id: `tmp-${Date.now()}`,
    };

    if (isTypingRef.current) {
      isTypingRef.current = false;
      wsSend("typing.stop", { conversation_id: activeId });
    }

    setDraft("");
    setReplyTo(null);
    setPendingAttachments([]);
    setEmojiOpen(false);

    const sentViaWs = wsSend("message.send", payload);
    if (!sentViaWs) {
      try {
        await chatApi.sendMessage(activeId, payload);
      } catch (err) {
        toast.error(getErrorMessage(err));
      }
    }
  };

  const handleDeleteMessage = async (msg: Message) => {
    try {
      await chatApi.deleteMessage(msg.id);
    } catch (err) {
      toast.error(getErrorMessage(err));
    }
  };

  const runMessageSearch = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeId || !msgSearchQ.trim()) return;
    try {
      setSearchResults(await chatApi.searchMessages(msgSearchQ.trim(), activeId));
    } catch (err) {
      toast.error(getErrorMessage(err));
    }
  };

  const filteredConvs = conversations.filter((c) => {
    if (!convSearch.trim() || !user) return true;
    return getConversationTitle(c, user.id).toLowerCase().includes(convSearch.toLowerCase());
  });

  const activeOther = activeConv && user ? getOtherUser(activeConv, user.id) : undefined;
  const typingUsers = (activeId ? typingMap[activeId] || [] : [])
    .filter((id) => id !== user?.id)
    .map((id) => activeConv?.participants.find((p) => p.user.id === id)?.user.display_name)
    .filter(Boolean);

  if (!user) return null;

  return (
    <div className="flex h-screen overflow-hidden bg-slate-100 dark:bg-[#0b1120]">
      {/* Sidebar */}
      <aside
        className={`${
          activeId !== null ? "hidden md:flex" : "flex"
        } w-full flex-col border-r border-slate-200 bg-white md:w-80 lg:w-96 dark:border-slate-800 dark:bg-slate-900`}
      >
        <div className="flex items-center justify-between border-b border-slate-200 px-4 py-3.5 dark:border-slate-800">
          <div className="flex items-center gap-2.5">
            <Avatar name={user.display_name} src={user.avatar_url} online={wsStatus === "connected"} size="sm" />
            <div className="min-w-0">
              <p className="truncate text-sm font-bold">{user.display_name}</p>
              <p className="flex items-center gap-1.5 text-[11px] text-slate-500">
                <span
                  className={`h-1.5 w-1.5 rounded-full ${
                    wsStatus === "connected"
                      ? "bg-emerald-500"
                      : wsStatus === "connecting"
                      ? "bg-amber-400"
                      : "bg-rose-500"
                  }`}
                />
                {wsStatus === "connected" ? "Connected" : wsStatus}
              </p>
            </div>
          </div>
          <div className="flex items-center gap-1">
            <InstallButton compact />
            <button
              onClick={() => setNewChatOpen(true)}
              className="rounded-lg p-2 text-slate-500 hover:bg-slate-100 hover:text-brand-600 dark:hover:bg-slate-800"
              title="New chat or group"
            >
              <MessageSquarePlus className="h-4 w-4" />
            </button>
            <button
              onClick={toggle}
              className="rounded-lg p-2 text-slate-500 hover:bg-slate-100 dark:hover:bg-slate-800"
              title="Toggle theme"
            >
              {isDark ? <Sun className="h-4 w-4" /> : <Moon className="h-4 w-4" />}
            </button>
            <button
              onClick={() => setProfileOpen(true)}
              className="rounded-lg p-2 text-slate-500 hover:bg-slate-100 dark:hover:bg-slate-800"
              title="Profile settings"
            >
              <Settings className="h-4 w-4" />
            </button>
            <button
              onClick={logout}
              className="rounded-lg p-2 text-slate-500 hover:bg-rose-500/10 hover:text-rose-500"
              title="Logout"
            >
              <LogOut className="h-4 w-4" />
            </button>
          </div>
        </div>

        <div className="p-3">
          <div className="relative">
            <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />
            <input
              type="text"
              placeholder="Search conversations…"
              value={convSearch}
              onChange={(e) => setConvSearch(e.target.value)}
              className="input-field py-2 pl-9 text-xs"
            />
          </div>
        </div>

        <div className="flex-1 overflow-y-auto px-2 pb-3">
          {loadingConvs ? (
            <p className="py-10 text-center text-xs text-slate-400">Loading chats…</p>
          ) : filteredConvs.length === 0 ? (
            <div className="px-4 py-12 text-center">
              <p className="text-sm font-semibold text-slate-600 dark:text-slate-300">
                No conversations yet
              </p>
              <p className="mt-1 text-xs text-slate-500">Start a direct chat or create a group.</p>
              <button onClick={() => setNewChatOpen(true)} className="btn-primary mt-4 px-4 py-2 text-xs">
                <MessageSquarePlus className="h-3.5 w-3.5" /> Start Chat
              </button>
            </div>
          ) : (
            filteredConvs.map((c) => {
              const title = getConversationTitle(c, user.id);
              const other = getOtherUser(c, user.id);
              const active = c.id === activeId;
              const isTyping = (typingMap[c.id] || []).some((id) => id !== user.id);
              return (
                <button
                  key={c.id}
                  onClick={() => setActiveId(c.id)}
                  className={`mb-1 flex w-full items-center gap-3 rounded-xl px-3 py-2.5 text-left transition ${
                    active
                      ? "bg-brand-50 dark:bg-brand-500/15"
                      : "hover:bg-slate-100 dark:hover:bg-slate-800/70"
                  }`}
                >
                  <Avatar
                    name={title}
                    src={getConversationAvatar(c, user.id)}
                    online={other?.is_online}
                    isGroup={c.type === "group"}
                  />
                  <div className="min-w-0 flex-1">
                    <div className="flex items-center justify-between gap-2">
                      <p className="truncate text-sm font-semibold">{title}</p>
                      <span className="shrink-0 text-[10px] text-slate-400">
                        {formatShortTime(c.last_message?.created_at || c.updated_at)}
                      </span>
                    </div>
                    <div className="mt-0.5 flex items-center justify-between gap-2">
                      <p className="truncate text-xs text-slate-500 dark:text-slate-400">
                        {isTyping ? (
                          <span className="font-medium text-emerald-500">typing…</span>
                        ) : c.last_message ? (
                          c.last_message.content ||
                          (c.last_message.attachments.length ? "📎 Attachment" : "")
                        ) : (
                          "No messages yet"
                        )}
                      </p>
                      {c.unread_count > 0 && (
                        <span className="flex h-5 min-w-5 items-center justify-center rounded-full bg-brand-600 px-1.5 text-[10px] font-bold text-white">
                          {c.unread_count}
                        </span>
                      )}
                    </div>
                  </div>
                </button>
              );
            })
          )}
        </div>
      </aside>

      {/* Main chat window */}
      <main className={`${activeId === null ? "hidden md:flex" : "flex"} min-w-0 flex-1 flex-col`}>
        {!activeConv ? (
          <div className="flex flex-1 flex-col items-center justify-center p-8 text-center">
            <div className="flex h-16 w-16 items-center justify-center rounded-2xl bg-brand-500/15 text-brand-500">
              <Users className="h-8 w-8" />
            </div>
            <h2 className="mt-4 text-xl font-bold">Welcome to PulseChat</h2>
            <p className="mt-1.5 max-w-sm text-sm text-slate-500">
              Select a conversation or start a new one-to-one or group chat with real-time delivery,
              typing indicators, read receipts, and file sharing.
            </p>
            <button onClick={() => setNewChatOpen(true)} className="btn-primary mt-5">
              <MessageSquarePlus className="h-4 w-4" /> New Conversation
            </button>
          </div>
        ) : (
          <>
            {/* Chat Header */}
            <header className="flex items-center justify-between border-b border-slate-200 bg-white px-4 py-3 dark:border-slate-800 dark:bg-slate-900">
              <div className="flex items-center gap-3">
                <button
                  onClick={() => setActiveId(null)}
                  className="rounded-lg p-1.5 text-slate-500 hover:bg-slate-100 md:hidden dark:hover:bg-slate-800"
                >
                  <ArrowLeft className="h-5 w-5" />
                </button>
                <Avatar
                  name={getConversationTitle(activeConv, user.id)}
                  src={getConversationAvatar(activeConv, user.id)}
                  online={activeOther?.is_online}
                  isGroup={activeConv.type === "group"}
                />
                <div>
                  <p className="text-sm font-bold">{getConversationTitle(activeConv, user.id)}</p>
                  <p className="text-xs text-slate-500">
                    {typingUsers.length > 0 ? (
                      <span className="font-medium text-emerald-500">
                        {typingUsers.join(", ")} typing…
                      </span>
                    ) : activeConv.type === "group" ? (
                      `${activeConv.participants.length} members`
                    ) : activeOther?.is_online ? (
                      <span className="text-emerald-500">Online</span>
                    ) : (
                      formatLastSeen(activeOther?.last_seen_at)
                    )}
                  </p>
                </div>
              </div>
              <div className="flex items-center gap-1">
                {activeConv.type === "direct" && activeOther && (
                  <>
                    <button
                      onClick={() => startCall(activeConv.id, activeOther, "audio")}
                      className="rounded-lg p-2 text-slate-500 hover:bg-slate-100 hover:text-emerald-600 dark:hover:bg-slate-800"
                      title="Voice call"
                      aria-label="Start voice call"
                    >
                      <Phone className="h-4 w-4" />
                    </button>
                    <button
                      onClick={() => startCall(activeConv.id, activeOther, "video")}
                      className="rounded-lg p-2 text-slate-500 hover:bg-slate-100 hover:text-brand-600 dark:hover:bg-slate-800"
                      title="Video call"
                      aria-label="Start video call"
                    >
                      <Video className="h-4 w-4" />
                    </button>
                  </>
                )}
                <button
                  onClick={() => setMsgSearchOpen((v) => !v)}
                  className="rounded-lg p-2 text-slate-500 hover:bg-slate-100 dark:hover:bg-slate-800"
                  title="Search messages"
                >
                  <Search className="h-4 w-4" />
                </button>
                {activeConv.type === "group" && (
                  <button
                    onClick={() => setGroupInfoOpen(true)}
                    className="rounded-lg p-2 text-slate-500 hover:bg-slate-100 dark:hover:bg-slate-800"
                    title="Group info & members"
                  >
                    <Users className="h-4 w-4" />
                  </button>
                )}
              </div>
            </header>

            {/* Optional in-chat search */}
            {msgSearchOpen && (
              <div className="border-b border-slate-200 bg-slate-50 px-4 py-2.5 dark:border-slate-800 dark:bg-slate-900/70">
                <form onSubmit={runMessageSearch} className="flex gap-2">
                  <input
                    type="text"
                    placeholder="Search messages in this chat…"
                    value={msgSearchQ}
                    onChange={(e) => setMsgSearchQ(e.target.value)}
                    className="input-field py-1.5 text-xs"
                  />
                  <button type="submit" className="btn-primary py-1.5 text-xs">
                    Find
                  </button>
                  <button
                    type="button"
                    onClick={() => {
                      setMsgSearchOpen(false);
                      setSearchResults([]);
                    }}
                    className="btn-secondary py-1.5 text-xs"
                  >
                    <X className="h-3.5 w-3.5" />
                  </button>
                </form>
                {searchResults.length > 0 && (
                  <div className="mt-2 max-h-32 space-y-1 overflow-y-auto text-xs">
                    {searchResults.map((r) => (
                      <div key={r.id} className="rounded-lg bg-white px-2.5 py-1.5 dark:bg-slate-800">
                        <span className="font-semibold">{r.sender?.display_name}:</span> {r.content}
                      </div>
                    ))}
                  </div>
                )}
              </div>
            )}

            {/* Messages */}
            <div className="flex-1 space-y-2.5 overflow-y-auto px-4 py-4">
              {hasMore && (
                <div className="text-center">
                  <button
                    onClick={() => nextCursor && loadMessages(activeConv.id, nextCursor)}
                    className="btn-secondary px-3 py-1 text-xs"
                  >
                    Load older messages
                  </button>
                </div>
              )}

              {loadingMsgs && messages.length === 0 ? (
                <p className="py-12 text-center text-xs text-slate-400">Loading messages…</p>
              ) : messages.length === 0 ? (
                <p className="py-12 text-center text-xs text-slate-400">
                  No messages yet. Say hello!
                </p>
              ) : (
                messages.map((m) => {
                  const mine = m.sender?.id === user.id;
                  return (
                    <div
                      key={m.id}
                      className={`group flex flex-col ${mine ? "items-end" : "items-start"}`}
                    >
                      <div className="flex max-w-[82%] items-end gap-1.5 sm:max-w-[68%]">
                        {!mine && activeConv.type === "group" && (
                          <Avatar
                            name={m.sender?.display_name || "?"}
                            src={m.sender?.avatar_url}
                            size="sm"
                          />
                        )}
                        <div
                          className={`rounded-2xl px-3.5 py-2 text-sm shadow-sm ${
                            mine
                              ? "rounded-br-sm bg-brand-600 text-white"
                              : "rounded-bl-sm bg-white text-slate-900 dark:bg-slate-800 dark:text-slate-100"
                          } ${m.is_deleted ? "italic opacity-65" : ""}`}
                        >
                          {!mine && activeConv.type === "group" && (
                            <p className="mb-0.5 text-[11px] font-bold text-brand-500">
                              {m.sender?.display_name}
                            </p>
                          )}

                          {m.reply_to && (
                            <div
                              className={`mb-1.5 rounded-lg border-l-2 px-2 py-1 text-xs ${
                                mine
                                  ? "border-indigo-200 bg-white/15 text-indigo-50"
                                  : "border-brand-500 bg-slate-100 text-slate-600 dark:bg-slate-900/60 dark:text-slate-300"
                              }`}
                            >
                              <span className="font-semibold">{m.reply_to.sender_name}: </span>
                              <span className="line-clamp-1">{m.reply_to.content}</span>
                            </div>
                          )}

                          {m.attachments.map((att) =>
                            att.is_image ? (
                              <a key={att.id} href={att.url} target="_blank" rel="noreferrer">
                                <img
                                  src={att.url}
                                  alt={att.original_name}
                                  className="mb-1.5 max-h-60 rounded-xl object-cover"
                                />
                              </a>
                            ) : (
                              <a
                                key={att.id}
                                href={att.url}
                                target="_blank"
                                rel="noreferrer"
                                className={`mb-1.5 flex items-center gap-2 rounded-xl px-3 py-2 text-xs ${
                                  mine
                                    ? "bg-white/15 text-white hover:bg-white/25"
                                    : "bg-slate-100 text-slate-700 hover:bg-slate-200 dark:bg-slate-900 dark:text-slate-200"
                                }`}
                              >
                                <FileText className="h-4 w-4 shrink-0" />
                                <span className="truncate">{att.original_name}</span>
                                <span className="opacity-70">{formatBytes(att.size_bytes)}</span>
                                <Download className="h-3.5 w-3.5 shrink-0" />
                              </a>
                            )
                          )}

                          {m.content && <p className="whitespace-pre-wrap break-words">{m.content}</p>}

                          <div
                            className={`mt-1 flex items-center justify-end gap-1 text-[10px] ${
                              mine ? "text-indigo-100" : "text-slate-400"
                            }`}
                          >
                            {m.is_edited && <span>edited</span>}
                            <span>{formatShortTime(m.created_at)}</span>
                            {mine &&
                              (m.status === "read" ? (
                                <CheckCheck className="h-3 w-3 text-sky-300" />
                              ) : m.status === "delivered" ? (
                                <CheckCheck className="h-3 w-3 opacity-80" />
                              ) : (
                                <Check className="h-3 w-3 opacity-80" />
                              ))}
                          </div>
                        </div>
                      </div>

                      {!m.is_deleted && (
                        <div className="mt-0.5 hidden items-center gap-1 group-hover:flex">
                          <button
                            onClick={() => setReplyTo(m)}
                            className="rounded p-1 text-slate-400 hover:bg-slate-200/70 hover:text-slate-700 dark:hover:bg-slate-800"
                            title="Reply"
                          >
                            <Reply className="h-3 w-3" />
                          </button>
                          {mine && (
                            <>
                              <button
                                onClick={() => {
                                  setEditingMsg(m);
                                  setDraft(m.content);
                                }}
                                className="rounded p-1 text-slate-400 hover:bg-slate-200/70 hover:text-slate-700 dark:hover:bg-slate-800"
                                title="Edit"
                              >
                                <Pencil className="h-3 w-3" />
                              </button>
                              <button
                                onClick={() => handleDeleteMessage(m)}
                                className="rounded p-1 text-slate-400 hover:bg-rose-500/10 hover:text-rose-500"
                                title="Delete"
                              >
                                <Trash2 className="h-3 w-3" />
                              </button>
                            </>
                          )}
                        </div>
                      )}
                    </div>
                  );
                })
              )}
              <div ref={messagesEndRef} />
            </div>

            {/* Reply / Edit / Attachments preview */}
            {(replyTo || editingMsg || pendingAttachments.length > 0) && (
              <div className="space-y-1.5 border-t border-slate-200 bg-slate-50 px-4 py-2 text-xs dark:border-slate-800 dark:bg-slate-900/90">
                {replyTo && (
                  <div className="flex items-center justify-between">
                    <span className="truncate text-slate-600 dark:text-slate-300">
                      Replying to <strong>{replyTo.sender?.display_name}</strong>: {replyTo.content}
                    </span>
                    <button onClick={() => setReplyTo(null)}>
                      <X className="h-3.5 w-3.5 text-slate-400" />
                    </button>
                  </div>
                )}
                {editingMsg && (
                  <div className="flex items-center justify-between">
                    <span className="text-brand-600 dark:text-brand-400">Editing message…</span>
                    <button
                      onClick={() => {
                        setEditingMsg(null);
                        setDraft("");
                      }}
                    >
                      <X className="h-3.5 w-3.5 text-slate-400" />
                    </button>
                  </div>
                )}
                {pendingAttachments.length > 0 && (
                  <div className="flex flex-wrap gap-2">
                    {pendingAttachments.map((a) => (
                      <span
                        key={a.id}
                        className="inline-flex items-center gap-1.5 rounded-full bg-brand-500/15 px-2.5 py-1 text-brand-600 dark:text-brand-300"
                      >
                        {a.original_name}
                        <button
                          onClick={() =>
                            setPendingAttachments((prev) => prev.filter((x) => x.id !== a.id))
                          }
                        >
                          <X className="h-3 w-3" />
                        </button>
                      </span>
                    ))}
                  </div>
                )}
              </div>
            )}

            {/* Message Input */}
            <form
              onSubmit={handleSend}
              className="relative flex items-center gap-2 border-t border-slate-200 bg-white px-4 py-3 dark:border-slate-800 dark:bg-slate-900"
            >
              {emojiOpen && (
                <EmojiPicker onPick={(emoji) => handleTyping(`${draft}${emoji}`)} />
              )}
              <button
                type="button"
                onClick={() => setEmojiOpen((v) => !v)}
                className="rounded-xl p-2 text-slate-500 hover:bg-slate-100 dark:hover:bg-slate-800"
                title="Emoji"
              >
                <Smile className="h-5 w-5" />
              </button>
              <label
                className="cursor-pointer rounded-xl p-2 text-slate-500 hover:bg-slate-100 dark:hover:bg-slate-800"
                title="Attach image or file"
              >
                <Paperclip className={`h-5 w-5 ${uploading ? "animate-pulse text-brand-500" : ""}`} />
                <input
                  type="file"
                  className="hidden"
                  onChange={(e) => handleFileUpload(e.target.files?.[0])}
                />
              </label>
              <input
                type="text"
                placeholder="Type a message…"
                value={draft}
                onChange={(e) => handleTyping(e.target.value)}
                className="input-field flex-1"
              />
              <button type="submit" className="btn-primary px-4">
                <Send className="h-4 w-4" />
              </button>
            </form>
          </>
        )}
      </main>

      <NewChatModal
        open={newChatOpen}
        onClose={() => setNewChatOpen(false)}
        onCreated={(conv) => {
          setConversations((prev) =>
            prev.some((c) => c.id === conv.id) ? prev : [conv, ...prev]
          );
          setActiveId(conv.id);
        }}
      />

      <GroupInfoModal
        open={groupInfoOpen}
        conversation={activeConv}
        onClose={() => setGroupInfoOpen(false)}
        onUpdated={(updated) => {
          if (!updated) {
            setConversations((prev) => prev.filter((c) => c.id !== activeId));
            setActiveId(null);
          } else {
            setConversations((prev) => prev.map((c) => (c.id === updated.id ? updated : c)));
          }
        }}
      />

      <ProfileModal open={profileOpen} onClose={() => setProfileOpen(false)} />

      <CallModal
        call={activeCall}
        localStream={localStream}
        remoteStream={remoteStream}
        onAccept={acceptCall}
        onReject={rejectCall}
        onEnd={endCall}
        onToggleMute={toggleMute}
        onToggleCamera={toggleCamera}
      />
    </div>
  );
}
