"use client";

import { useEffect, useId, useRef, type ReactNode } from "react";

// 명세 4.3 모달 규칙: 제목, 본문, 확인과 취소, 닫기 버튼, ESC와 배경 클릭으로 닫기, 닫힌 뒤 원래 위치로 포커스 복귀.
// 브라우저 기본 <dialog>를 써서 포커스 가두기와 ESC 처리를 직접 구현하지 않는다.
// 닫기 경로(버튼, 배경, ESC)는 모두 dialog의 close 이벤트 하나로 모아 onClose가 한 번만 불리게 한다.
export function Modal({
  open,
  title,
  onClose,
  children,
  actions,
  wide = false,
  busy = false,
  framed = false,
  ratingFrame,
}: {
  open: boolean;
  title: string;
  onClose: () => void;
  children: ReactNode;
  actions?: ReactNode;
  wide?: boolean;
  // 저장 중에는 ESC, 배경, 닫기 버튼으로 닫히지 않게 막는다.
  busy?: boolean;
  // 별점 팝업처럼 버건디 내부 테두리를 두르는 변형.
  framed?: boolean;
  // 별점 화면만 원본 팝업의 크기와 제목 배치를 사용한다.
  ratingFrame?: "star" | "stamp";
}) {
  const ref = useRef<HTMLDialogElement>(null);
  const returnFocus = useRef<HTMLElement | null>(null);
  const titleId = useId();

  useEffect(() => {
    const dialog = ref.current;
    if (!dialog) return;
    if (open && !dialog.open) {
      returnFocus.current = document.activeElement as HTMLElement | null;
      dialog.showModal();
    } else if (!open && dialog.open) {
      dialog.close();
    }
  }, [open]);

  return (
    <dialog
      ref={ref}
      aria-labelledby={titleId}
      onClose={() => {
        returnFocus.current?.focus();
        onClose();
      }}
      onCancel={(event) => {
        if (busy) event.preventDefault();
      }}
      onClick={(event) => {
        // 배경(dialog 자신)을 눌렀을 때만 닫는다. 본문 안쪽 클릭은 무시한다.
        if (event.target === event.currentTarget && !busy) event.currentTarget.close();
      }}
      data-rating-frame={ratingFrame}
      className={`m-auto ${ratingFrame ? "w-[460px] bg-ticket-paper" : wide ? "w-[860px] bg-paper" : "w-[480px] bg-paper"} max-w-[calc(100vw-32px)] ${ratingFrame === "star" ? "rounded-none" : ratingFrame === "stamp" ? "rounded-[20px]" : "rounded-2xl"} p-0 text-ink shadow-2xl backdrop:bg-ink/50 ${framed ? "border-[1.5px] border-accent" : ""}`}
    >
      <div className={ratingFrame ? "relative" : "flex flex-col gap-6 p-8"}>
        <div className={ratingFrame ? "absolute inset-x-0 top-0 z-10" : "flex items-start justify-between gap-4"}>
          <h2 id={titleId} className={ratingFrame ? `absolute font-bold ${ratingFrame === "star" ? "left-[26.5px] top-[23.5px] text-[30px] leading-[36px]" : "left-[30.5px] top-[26.5px] text-[clamp(24px,7vw,34px)] leading-[41px]"}` : "text-xl font-bold"}>
            {title}
          </h2>
          <button type="button" onClick={() => ref.current?.close()} disabled={busy} aria-label="닫기" className={ratingFrame ? `absolute right-[17px] top-[17px] flex h-11 w-11 items-center justify-center rounded-lg text-[28px] leading-none font-bold text-ink hover:bg-accent-soft focus-visible:outline-2 focus-visible:outline-accent disabled:opacity-40 ${ratingFrame === "stamp" ? "right-[7px] top-[7px] text-[22px]" : ""}` : "text-ink-muted hover:text-ink disabled:opacity-40"}>
            {ratingFrame ? <span aria-hidden="true">×</span> : (
            <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true">
              <path d="M6 6l12 12M18 6 6 18" />
            </svg>
            )}
          </button>
        </div>
        <div className="text-ink-muted">{children}</div>
        {actions && <div className="flex justify-end gap-3">{actions}</div>}
      </div>
    </dialog>
  );
}
