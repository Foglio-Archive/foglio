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
}: {
  open: boolean;
  title: string;
  onClose: () => void;
  children: ReactNode;
  actions?: ReactNode;
  wide?: boolean;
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
      onClick={(event) => {
        // 배경(dialog 자신)을 눌렀을 때만 닫는다. 본문 안쪽 클릭은 무시한다.
        if (event.target === event.currentTarget) event.currentTarget.close();
      }}
      className={`m-auto ${wide ? "w-[860px]" : "w-[480px]"} max-w-[calc(100vw-32px)] rounded-2xl bg-paper p-0 text-ink shadow-2xl backdrop:bg-ink/50`}
    >
      <div className="flex flex-col gap-6 p-8">
        <div className="flex items-start justify-between gap-4">
          <h2 id={titleId} className="text-xl font-bold">
            {title}
          </h2>
          <button type="button" onClick={() => ref.current?.close()} aria-label="닫기" className="text-ink-muted hover:text-ink">
            <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true">
              <path d="M6 6l12 12M18 6 6 18" />
            </svg>
          </button>
        </div>
        <div className="text-ink-muted">{children}</div>
        {actions && <div className="flex justify-end gap-3">{actions}</div>}
      </div>
    </dialog>
  );
}
