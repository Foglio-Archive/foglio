import { apiRequest } from "./client";
import type { Notification, NotificationPage, NotificationsReadAll } from "@/lib/types/notification";

export type NotificationsClient = {
  list: (page: number, signal?: AbortSignal) => Promise<NotificationPage>;
  read: (id: string) => Promise<Notification>;
  readAll: () => Promise<NotificationsReadAll>;
};

// 노션 03 10장: 세션 범위 알림만 조회하고 읽음은 멱등적으로 설정한다.
const realClient: NotificationsClient = {
  list: (page, signal) => apiRequest(`/api/me/notifications?page=${page}&page_size=20`, { signal }),
  read: (id) => apiRequest(`/api/me/notifications/${encodeURIComponent(id)}`, { method: "PATCH", body: { read: true } }),
  readAll: () => apiRequest("/api/me/notifications/read-all", { method: "POST" }),
};

// 명시적인 스위치에서만 예시 모듈을 불러와 실제 API 실패와 분리한다.
export async function createNotificationsClient(mockScenario: string | null): Promise<NotificationsClient> {
  if (mockScenario === null) return realClient;
  const { createMockNotifications } = await import("./mock/notifications");
  return createMockNotifications(mockScenario);
}
