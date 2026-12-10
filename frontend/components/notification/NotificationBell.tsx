"use client";

import Image from "next/image";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useEffect, useId, useRef, useState } from "react";

import { useNotifications } from "@/lib/api/useNotifications";
import type { NotificationReason } from "@/lib/types/notification";

const REASON_LABEL: Record<NotificationReason, string> = {
  artist: "좋아하는 아티스트",
  watchlist: "보고 싶은 목록",
};
const dateFormat = new Intl.DateTimeFormat("ko-KR", {
  timeZone: "Asia/Seoul", month: "2-digit", day: "2-digit",
});
const focusClass = "focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent";

// URL 스위치 변경 시 저장소를 분리해 예시 상태가 실제 응답에 섞이지 않게 한다.
export function NotificationBell() {
  const params = useSearchParams();
  const scenario = params.get("notif_mock") === "1" ? params.get("notif_scenario") ?? "default" : null;
  return <NotificationDropdown key={scenario ?? "real"} mockScenario={scenario} />;
}

// WF-16 드롭다운에서 상세 링크와 읽음 버튼을 분리해 실패 복원을 확인할 수 있게 한다.
function NotificationDropdown({ mockScenario }: { mockScenario: string | null }) {
  const notifications = useNotifications(mockScenario);
  const { data, loading, error, mutationError, pending } = notifications;
  const [open, setOpen] = useState(false);
  const rootRef = useRef<HTMLDivElement>(null);
  const panelRef = useRef<HTMLDivElement>(null);
  const bellRef = useRef<HTMLButtonElement>(null);
  const panelId = useId();
  const unread = data?.unread_count ?? 0;

  // 열기 시 패널로 초점을 옮기고 Escape 시 종 버튼으로 복귀한다.
  useEffect(() => {
    if (!open) return;
    panelRef.current?.focus();
    const onPointer = (event: PointerEvent) => {
      if (!rootRef.current?.contains(event.target as Node)) setOpen(false);
    };
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        setOpen(false);
        bellRef.current?.focus();
      }
    };
    document.addEventListener("pointerdown", onPointer);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("pointerdown", onPointer);
      document.removeEventListener("keydown", onKey);
    };
  }, [open]);

  // 사용자 열기 요청에서만 재조회해 렌더마다 중복 요청하지 않는다.
  const toggle = () => {
    if (!open && !loading && !error) void notifications.refresh();
    setOpen((value) => !value);
  };

  return (
    <div ref={rootRef} className="relative" onBlurCapture={(event) => {
      if (event.relatedTarget && !event.currentTarget.contains(event.relatedTarget as Node)) setOpen(false);
    }}>
      <button ref={bellRef} type="button" aria-label={unread > 0 ? `알림, 읽지 않은 알림 ${unread}개` : "알림"}
        aria-expanded={open} aria-haspopup="dialog" aria-controls={open ? panelId : undefined} title="알림"
        onClick={toggle} className={`relative grid size-9 place-items-center rounded lg:size-[34px] ${focusClass}`}>
        <Image src="/icons/bell.svg" alt="" width={34} height={34} className="size-6 lg:size-[34px]" />
        {unread > 0 && <span aria-hidden="true" className="absolute -top-2 -right-2 min-w-5 rounded-full bg-accent px-1 text-center text-[10px] leading-5 font-bold text-surface">
          {unread > 99 ? "99+" : unread}
        </span>}
      </button>
      {open && (
        <div id={panelId} ref={panelRef} role="dialog" aria-label="알림 목록" tabIndex={-1}
          className="fixed top-24 right-4 left-4 z-40 flex max-h-[calc(100dvh-7rem)] flex-col overflow-hidden rounded-xl border border-line bg-surface shadow-xl outline-none sm:absolute sm:top-[63px] sm:right-0 sm:left-auto sm:w-[420px] lg:-right-[57px]">
          <div className="mx-5 flex min-h-[67px] shrink-0 items-center justify-between gap-3 border-b border-line">
            <h2 className="text-[27px] font-bold">알림</h2>
            <button type="button" disabled={!data || unread === 0 || pending !== null || loading || Boolean(error)}
              onClick={() => void notifications.markRead()}
              className={`min-h-11 shrink-0 rounded text-sm font-bold text-accent disabled:text-ink-muted ${focusClass}`}>
              {pending === "all" ? "처리 중..." : "모두 읽음"}
            </button>
          </div>
          <div className="overflow-y-auto px-5 pb-5" aria-busy={loading}>
            {loading && <p role="status" className="py-3 text-sm text-ink-muted">알림을 불러오는 중...</p>}
            {error && <div role="alert" className="py-5 text-sm">
              <p>{error}</p>
              <button type="button" onClick={() => void notifications.refresh()} disabled={loading}
                className={`mt-3 min-h-11 rounded border border-line px-4 font-bold text-accent ${focusClass}`}>다시 시도</button>
            </div>}
            {mutationError && <p role="alert" className="py-3 text-sm text-accent">{mutationError}</p>}
            {!loading && !error && data?.items.length === 0 && <div role="status" className="py-12 text-center">
              <p className="font-bold">새 알림이 없어요.</p>
              <p className="mt-2 text-sm text-ink-muted">관심 작품과 좋아하는 아티스트의 개봉 소식을 알려드려요.</p>
            </div>}
            {data && data.items.length > 0 && <ul aria-label="개봉 알림">
              {data.items.map((item) => (
                <li key={item.id} className="flex gap-3 border-b border-line py-[15px]">
                  {item.poster_url ? <Image src={item.poster_url} alt="" width={52} height={72} className="h-[72px] w-[52px] shrink-0 rounded-md object-cover" />
                    : <div aria-hidden="true" className="grid h-[72px] w-[52px] shrink-0 place-items-center rounded-md bg-line text-[10px] text-ink-muted">포스터</div>}
                  <div className="min-w-0 flex-1">
                    <Link href={`/movies/${item.movie_id}${mockScenario !== null ? `?notif_mock=1&notif_scenario=${encodeURIComponent(mockScenario)}` : ""}`}
                      prefetch={false} onClick={() => setOpen(false)}
                      className={`block rounded ${focusClass}`}>
                      <p className="line-clamp-2 text-[15px] leading-[21px] font-bold break-words">{item.message}</p>
                      <p className="mt-2 line-clamp-2 text-sm break-words text-ink-muted" title={item.title}>{item.title}</p>
                    </Link>
                    <div className="mt-1 flex flex-wrap gap-x-2 gap-y-1 text-[10px] text-ink-muted">
                      {item.reasons.map((reason) => <span key={reason} className="rounded bg-accent-soft/50 px-1">{REASON_LABEL[reason]}</span>)}
                      <time dateTime={item.created_at}>{dateFormat.format(new Date(item.created_at))}</time>
                    </div>
                  </div>
                  <div className="flex w-11 shrink-0 flex-col items-center justify-between">
                    <span className="text-[10px] text-ink-muted">{item.is_read ? "읽음" : <><span aria-hidden="true" className="mx-auto mb-1 block size-[9px] rounded-full bg-accent" />읽지 않음</>}</span>
                    <button type="button" aria-label={`${item.title} ${item.is_read ? "읽음" : "읽음 처리"}`} disabled={item.is_read || pending !== null || loading || Boolean(error)}
                      onClick={() => void notifications.markRead(item.id)}
                      className={`min-h-11 rounded text-[11px] font-bold text-accent disabled:text-ink-muted ${focusClass}`}>{item.is_read ? "읽음" : "읽기"}</button>
                  </div>
                </li>
              ))}
            </ul>}
            {data?.has_next && !error && <button type="button" disabled={loading || pending !== null}
              onClick={() => void notifications.loadMore()} className={`mt-3 min-h-11 w-full rounded border border-line text-sm font-bold text-accent disabled:text-ink-muted ${focusClass}`}>알림 더 보기</button>}
          </div>
        </div>
      )}
    </div>
  );
}
