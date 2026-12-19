import { api } from "./api";
import type {
  Attachment,
  Conversation,
  Message,
  MessagesPage,
  TokenPairResponse,
  UserProfile,
  UserSummary,
} from "../types/chat";

export const chatApi = {
  // Auth
  register: (payload: { username: string; email: string; display_name: string; password: string }) =>
    api.post<TokenPairResponse>("/auth/register", payload).then((r) => r.data),
  login: (payload: { email: string; password: string }) =>
    api.post<TokenPairResponse>("/auth/login", payload).then((r) => r.data),
  logout: (refresh_token: string | null) =>
    api.post("/auth/logout", { refresh_token }).then((r) => r.data),
  me: () => api.get<UserProfile>("/auth/me").then((r) => r.data),
  updateProfile: (payload: { display_name?: string; bio?: string | null }) =>
    api.put<UserProfile>("/auth/me", payload).then((r) => r.data),
  uploadAvatar: (file: File) => {
    const fd = new FormData();
    fd.append("file", file);
    return api.post<UserProfile>("/auth/me/avatar", fd).then((r) => r.data);
  },

  // Users
  searchUsers: (q: string) =>
    api.get<UserSummary[]>("/users/search", { params: { q } }).then((r) => r.data),

  // Conversations
  listConversations: () => api.get<Conversation[]>("/conversations").then((r) => r.data),
  createDirect: (user_id: number) =>
    api.post<Conversation>("/conversations/direct", { user_id }).then((r) => r.data),
  createGroup: (payload: { name: string; description?: string; member_ids: number[] }) =>
    api.post<Conversation>("/conversations/group", payload).then((r) => r.data),
  updateGroup: (convId: number, payload: { name?: string; description?: string | null }) =>
    api.patch<Conversation>(`/conversations/${convId}`, payload).then((r) => r.data),
  uploadGroupAvatar: (convId: number, file: File) => {
    const fd = new FormData();
    fd.append("file", file);
    return api.post<Conversation>(`/conversations/${convId}/avatar`, fd).then((r) => r.data);
  },
  addParticipants: (convId: number, user_ids: number[]) =>
    api.post<Conversation>(`/conversations/${convId}/participants`, { user_ids }).then((r) => r.data),
  removeParticipant: (convId: number, userId: number) =>
    api.delete<Conversation>(`/conversations/${convId}/participants/${userId}`).then((r) => r.data),
  listMessages: (convId: number, before_id?: number, limit = 40) =>
    api
      .get<MessagesPage>(`/conversations/${convId}/messages`, { params: { before_id, limit } })
      .then((r) => r.data),
  markRead: (convId: number, last_read_message_id: number) =>
    api.post(`/conversations/${convId}/read`, { last_read_message_id }).then((r) => r.data),
  searchMessages: (q: string, conversation_id?: number) =>
    api
      .get<Message[]>("/conversations/search/messages", { params: { q, conversation_id } })
      .then((r) => r.data),

  // Messages
  sendMessage: (
    convId: number,
    payload: { content: string; reply_to_id?: number | null; attachment_ids?: number[]; client_temp_id?: string }
  ) => api.post<Message>(`/conversations/${convId}/messages`, payload).then((r) => r.data),
  editMessage: (messageId: number, content: string) =>
    api.patch<Message>(`/messages/${messageId}`, { content }).then((r) => r.data),
  deleteMessage: (messageId: number) =>
    api.delete<Message>(`/messages/${messageId}`).then((r) => r.data),

  // Uploads
  uploadAttachment: (file: File) => {
    const fd = new FormData();
    fd.append("file", file);
    return api.post<Attachment>("/uploads", fd).then((r) => r.data);
  },
};
