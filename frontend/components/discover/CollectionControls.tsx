"use client";

import { type ReactNode, useEffect, useId, useRef, useState } from "react";
import styles from "@/components/search/Search.module.css";

// 검색과 더보기에서 같은 페이지 경계와 드롭다운 닫기 규칙을 사용한다.
export function Pagination({ page, totalPages, hasNext, onPage, classes = styles }: { page: number; totalPages: number | null; hasNext: boolean; onPage: (page: number) => void; classes?: Record<string, string> }) {
  if (totalPages === null) return <nav aria-label="페이지" className={classes.pagination}><button type="button" disabled={page <= 1} onClick={() => onPage(page - 1)}>이전</button><span>{page}페이지</span><button type="button" disabled={!hasNext} onClick={() => onPage(page + 1)}>다음</button></nav>;
  if (totalPages < 1) return null;
  // 현재 페이지를 가운데에 두고 최대 5개 번호를 보여 준다.
  const start = Math.max(1, Math.min(page - 2, totalPages - 4));
  const pages = Array.from({ length: Math.min(5, totalPages) }, (_, index) => start + index);
  return (
    <nav aria-label="페이지" className={classes.pagination}>
      <button type="button" aria-label="이전 페이지" disabled={page <= 1} onClick={() => onPage(page - 1)}>‹</button>
      {pages.map((value) => (
        <button key={value} type="button" aria-current={value === page ? "page" : undefined} aria-label={`${value}페이지`} onClick={() => onPage(value)} disabled={value === page}>{value}</button>
      ))}
      <button type="button" aria-label="다음 페이지" disabled={!hasNext} onClick={() => onPage(page + 1)}>›</button>
    </nav>
  );
}

// 필터 칩 모양의 열기 버튼과 아래로 펼쳐지는 선택 목록. 바깥을 누르거나 ESC를 누르면 닫힌다.
export function Dropdown({ label, active = false, disabled = false, disabledHint, children, classes = styles }: { label: string; active?: boolean; disabled?: boolean; disabledHint?: string; children: ReactNode; classes?: Record<string, string> }) {
  const [open, setOpen] = useState(false);
  const rootRef = useRef<HTMLDivElement>(null);
  const panelId = useId();

  useEffect(() => {
    if (!open) return;
    const onPointer = (event: PointerEvent) => {
      if (!rootRef.current?.contains(event.target as Node)) setOpen(false);
    };
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        setOpen(false);
        rootRef.current?.querySelector("button")?.focus();
      }
    };
    document.addEventListener("pointerdown", onPointer);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("pointerdown", onPointer);
      document.removeEventListener("keydown", onKey);
    };
  }, [open]);

  return (
    <div ref={rootRef} className={classes.dropdown}>
      <button type="button" className={`${classes.chip} ${active ? classes.chipActive : ""}`} aria-expanded={open && !disabled} aria-controls={panelId} disabled={disabled} title={disabled ? disabledHint : undefined} onClick={() => setOpen((value) => !value)}>
        <span>{label}</span>
        <svg width="12" height="12" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M5 8h14l-7 9Z" /></svg>
      </button>
      {open && !disabled && <div id={panelId} className={classes.panel}>{children}</div>}
    </div>
  );
}

