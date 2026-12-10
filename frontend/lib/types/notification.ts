// 팀 노션 03 API 설계 10장의 알림 DTO. 필드 이름은 API 그대로 snake_case로 둔다.
export type NotificationReason = "artist" | "watchlist";

export type Notification = {
  id: string;
  movie_id: number;
  title: string;
  poster_url: string | null;
  reasons: NotificationReason[];
  message: string;
  created_at: string;
  read_at: string | null;
  is_read: boolean;
};

export type NotificationPage = {
  items: Notification[];
  page: number;
  page_size: number;
  total: number | null;
  total_pages: number | null;
  has_next: boolean;
  truncated: boolean;
  unread_count: number;
};

export type NotificationsReadAll = { unread_count: number; updated_count: number };
