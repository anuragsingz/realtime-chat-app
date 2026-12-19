export interface UserSummary {
  id: number;
  username: string;
  display_name: string;
  avatar_url?: string | null;
  is_online: boolean;
  last_seen_at?: string | null;
}

export interface UserProfile extends UserSummary {
  email: string;
  bio?: string | null;
  created_at: string;
}

export interface TokenPairResponse {
  access_token: string;
  refresh_token: string;
  token_type: string;
  expires_in: number;
  user: UserProfile;
}

export interface Attachment {
  id: number;
  storage_key: string;
  original_name: string;
  mime_type: string;
  size_bytes: number;
  is_image: boolean;
  url: string;
}

export interface ReplyPreview {
  id: number;
  sender_id?: number | null;
  sender_name: string;
  content: string;
  message_type: string;
  is_deleted: boolean;
}

export interface Message {
  id: number;
  conversation_id: number;
  sender?: UserSummary | null;
  content: string;
  message_type: string;
  reply_to?: ReplyPreview | null;
  attachments: Attachment[];
  client_temp_id?: string | null;
  status: "sent" | "delivered" | "read";
  read_by_count: number;
  is_edited: boolean;
  is_deleted: boolean;
  created_at: string;
  updated_at: string;
}

export interface Participant {
  user: UserSummary;
  role: "admin" | "member";
  joined_at: string;
  last_read_message_id?: number | null;
}

export interface Conversation {
  id: number;
  type: "direct" | "group";
  name?: string | null;
  description?: string | null;
  avatar_url?: string | null;
  created_by?: number | null;
  participants: Participant[];
  last_message?: Message | null;
  unread_count: number;
  created_at: string;
  updated_at: string;
}

export interface MessagesPage {
  items: Message[];
  has_more: boolean;
  next_cursor?: number | null;
}

export interface WsEnvelope {
  event: string;
  data: Record<string, unknown>;
}
