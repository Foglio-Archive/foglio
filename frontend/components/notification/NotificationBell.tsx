"use client";

import Image from "next/image";
import { useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";

import { MOCK_NOTIFICATIONS } from "@/lib/api/mock/notifications";
import type { Notification, NotificationReason } from "@/lib/types/notification";

const REASON_LABEL: Record<NotificationReason, string> = {
  artist: "좋아하는 아티스트",
  watchlist: "보고 싶은 목록",
};

// 서버와 브라우저의 현재 시각 차이로 화면이 어긋나지 않도록 "몇 시간 전" 대신 KST 날짜로 보여 준다.
const dateFormat = new Intl.DateTimeFormat("ko-KR", {
  timeZone: "Asia/Seoul",
  year: "numeric",
  month: "2-digit",
  day: "2-digit",
});

// WF-16 헤더 알림 드롭다운. 지금은 mock 데이터를 쓰고, FGL-11에서 GET /api/me/notifications로 바꾼다.
export function NotificationBell() {
  const router = useRouter();
  const [open, setOpen] = useState(false);
  const [items, setItems] = useState<Notification[]>(MOCK_NOTIFICATIONS.items);
  const rootRef = useRef<HTMLDivElement>(null);
  const unread = items.filter((item) => !item.is_read).length;

  // 드롭다운 바깥을 누르거나 ESC를 누르면 닫는다.
  useEffect(() => {
    if (!open) return;
    const onPointer = (event: PointerEvent) => {
      if (!rootRef.current?.contains(event.target as Node)) setOpen(false);
    };
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") setOpen(false);
    };
    document.addEventListener("pointerdown", onPointer);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("pointerdown", onPointer);
      document.removeEventListener("keydown", onKey);
    };
  }, [open]);

  const markRead = (id: string) =>
    setItems((prev) => prev.map((item) => (item.id === id ? { ...item, is_read: true } : item)));

  return (
    <div ref={rootRef} className="relative">
      <button
        type="button"
        aria-label={unread > 0 ? `알림, 읽지 않은 알림 ${unread}개` : "알림"}
        aria-expanded={open}
        aria-haspopup="true"
        title="알림"
        onClick={() => setOpen((value) => !value)}
        className="relative grid place-items-center hover:opacity-70"
      >
        {/* Figma 헤더 알림 아이콘(22:5) 원본, 34px */}
        <Image src="/icons/bell.svg" alt="" width={34} height={34} className="size-6 lg:size-[34px]" />
        {unread > 0 && <span aria-hidden="true" className="absolute -top-0.5 -right-0.5 size-2.5 rounded-full bg-accent" />}
      </button>

      {open && (
        // 프로필과 화면 여백을 남겨 좁은 화면에서도 알림창 왼쪽이 잘리지 않게 한다.
        <div className="absolute top-12 right-0 z-40 w-[400px] max-w-[calc(100vw-5rem)] rounded-2xl border border-line bg-paper shadow-xl">
          <div className="flex items-center justify-between border-b border-line px-5 py-4">
            <p className="font-bold">알림</p>
            <button
              type="button"
              disabled={unread === 0}
              onClick={() => setItems((prev) => prev.map((item) => ({ ...item, is_read: true })))}
              className="text-sm text-accent disabled:cursor-not-allowed disabled:text-ink-muted"
            >
              모두 읽음
            </button>
          </div>
          {items.length === 0 ? (
            <p className="px-5 py-10 text-center text-ink-muted">새 알림이 없어요.</p>
          ) : (
            <ul className="max-h-[480px] overflow-y-auto">
              {items.map((item) => (
                <li key={item.id}>
                  <button
                    type="button"
                    onClick={() => {
                      markRead(item.id);
                      setOpen(false);
                      router.push(`/movies/${item.movie_id}`);
                    }}
                    className="flex w-full gap-4 px-5 py-4 text-left hover:bg-accent-soft/50"
                  >
                    <div aria-hidden="true" className="h-16 w-11 shrink-0 rounded bg-line" />
                    <div className="flex min-w-0 flex-1 flex-col gap-1">
                      <p className="text-xs text-ink-muted">{item.reasons.map((reason) => REASON_LABEL[reason]).join(", ")}</p>
                      <p className="truncate font-bold">{item.title}</p>
                      <p className="text-sm">{item.message}</p>
                      <p className="text-xs text-ink-muted">{dateFormat.format(new Date(item.created_at))}</p>
                    </div>
                    {/* 색만으로 구분하지 않도록 읽지 않음은 점과 글자를 함께 보여 준다(명세 4.3). */}
                    {!item.is_read && (
                      <span className="flex shrink-0 items-start gap-1 text-xs text-accent">
                        <span aria-hidden="true" className="mt-1 size-2 rounded-full bg-accent" />
                        읽지 않음
                      </span>
                    )}
                  </button>
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
    </div>
  );
}
