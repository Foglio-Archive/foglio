import { ApiError } from "@/lib/api/errors";
import type { NotificationsClient } from "@/lib/api/notifications";
import type { NotificationPage } from "@/lib/types/notification";

// WF-16의 문구를 사용한 예시이며 실제 개봉 정보가 아니다.
export const MOCK_NOTIFICATIONS: NotificationPage = {
  items: [
    {
      id: "00000000-0000-4000-8000-000000000001", movie_id: 157336, title: "인터스텔라",
      poster_url: "/images/kino-interstellar.png", reasons: ["artist"],
      message: "좋아하는 감독의 신작이 개봉했어요!", created_at: "2026-12-10T00:00:00Z", read_at: null, is_read: false,
    },
    {
      id: "00000000-0000-4000-8000-000000000002", movie_id: 666277, title: "패스트 라이브즈",
      poster_url: "/images/kino-past-lives.png", reasons: ["watchlist"],
      message: "보고 싶은 목록의 영화가 개봉했어요!", created_at: "2026-12-10T00:00:00Z", read_at: null, is_read: false,
    },
    {
      id: "00000000-0000-4000-8000-000000000003", movie_id: 693134, title: "듄: 파트 투",
      poster_url: "/images/kino-dune.png", reasons: ["artist", "watchlist"],
      message: "두 조건에 해당하는 새 영화", created_at: "2026-12-10T00:00:00Z", read_at: "2026-12-10T03:00:00Z", is_read: true,
    },
  ],
  page: 1, page_size: 20, total: 3, total_pages: 1, has_next: false, truncated: false, unread_count: 2,
};

// 예시에도 지연과 취소를 적용해 로딩 및 변경 중 상태를 확인한다.
function delay(signal?: AbortSignal): Promise<void> {
  return new Promise((resolve, reject) => {
    if (signal?.aborted) return reject(new DOMException("Aborted", "AbortError"));
    const onAbort = () => {
      clearTimeout(timer);
      reject(new DOMException("Aborted", "AbortError"));
    };
    const timer = setTimeout(() => {
      signal?.removeEventListener("abort", onAbort);
      resolve();
    }, 250);
    signal?.addEventListener("abort", onAbort, { once: true });
  });
}

// 인스턴스별 저장소로 읽음 상태를 유지하며 실제 API에는 접근하지 않는다.
export function createMockNotifications(scenario: string): NotificationsClient {
  let items = structuredClone(MOCK_NOTIFICATIONS.items);
  let failedOnce = false;
  if (scenario === "empty") items = [];
  if (scenario === "overflow" || scenario === "paged") {
    items = Array.from({ length: scenario === "overflow" ? 105 : 23 }, (_, i) => ({
      ...items[i % items.length],
      id: `00000000-0000-4000-8000-${String(i + 1).padStart(12, "0")}`,
      title: i === 0 ? "아주 긴 영화 제목이 여러 줄에 걸쳐 표시되어도 읽음 버튼과 알림창이 화면 밖으로 밀리지 않는지 확인하는 영화" : items[i % items.length].title,
      is_read: false, read_at: null,
    }));
  }
  // 실패 시 상태를 바꾸지 않아 화면의 낙관적 변경 복원을 검증할 수 있다.
  const checkWrite = async () => {
    await delay();
    if (scenario === "read-error") throw new ApiError(503, "MOCK_UNAVAILABLE");
  };
  return {
    // 조회 오류는 첫 한 번만 발생시켜 재시도 성공까지 확인한다.
    async list(page, signal) {
      await delay(signal);
      if (scenario === "error" && !failedOnce) {
        failedOnce = true;
        throw new ApiError(503, "MOCK_UNAVAILABLE");
      }
      return structuredClone({ ...MOCK_NOTIFICATIONS, items: items.slice((page - 1) * 20, page * 20), page,
        total: items.length, total_pages: Math.ceil(items.length / 20), has_next: page * 20 < items.length,
        unread_count: items.filter((item) => !item.is_read).length });
    },
    // 최초 읽음 시각을 보존해 멱등 응답을 재현한다.
    async read(id) {
      await checkWrite();
      const item = items.find((item) => item.id === id);
      if (!item) throw new ApiError(404, "NOT_FOUND");
      item.read_at ??= new Date().toISOString();
      item.is_read = true;
      return structuredClone(item);
    },
    // 현재 페이지 밖의 알림까지 읽음 처리한다.
    async readAll() {
      await checkWrite();
      const updated_count = items.filter((item) => !item.is_read).length;
      for (const item of items) {
        item.read_at ??= new Date().toISOString();
        item.is_read = true;
      }
      return { unread_count: 0, updated_count };
    },
  };
}
