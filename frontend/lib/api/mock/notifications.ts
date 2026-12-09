import type { NotificationPage } from "@/lib/types/notification";

// mock: Web 알림 API(FGL-11)가 나오기 전까지 화면을 확인하는 가짜 응답이다.
// 문구는 Figma 명세 WF-16의 예시이며 실제 신작 정보가 아니다. 실제 API가 연결되면 이 파일을 지운다.
export const MOCK_NOTIFICATIONS: NotificationPage = {
  items: [
    {
      id: "mock-1",
      movie_id: 157336,
      title: "인터스텔라",
      poster_url: null,
      poster_path: "/gEU2QniE6E77NI6lCU6MxlNBvIx.jpg",
      reasons: ["artist", "watchlist"],
      message: "좋아하는 감독의 신작이 개봉했어요!",
      created_at: "2026-12-09T00:00:00Z",
      read_at: null,
      is_read: false,
    },
    {
      id: "mock-2",
      movie_id: 666277,
      title: "패스트 라이브즈",
      poster_url: null,
      poster_path: "/k3waqVXSnvCZWfJYNtdamTgTtTA.jpg",
      reasons: ["watchlist"],
      message: "보고 싶은 목록의 영화가 개봉했어요!",
      created_at: "2026-12-08T00:00:00Z",
      read_at: "2026-12-08T03:00:00Z",
      is_read: true,
    },
  ],
  page: 1,
  page_size: 20,
  total: 2,
  total_pages: 1,
  has_next: false,
  truncated: false,
  unread_count: 1,
};
