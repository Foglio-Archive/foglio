"use client";

import { useRef, useState, type KeyboardEvent } from "react";

import { Poster } from "@/components/movie/Poster";
import { Button } from "@/components/ui/Button";
import { Modal } from "@/components/ui/Modal";

import { formatRating, StarShape } from "./Stars";
import { useRatingSave, type RatingTarget } from "./useRatingDraft";
import styles from "./RatingModal.module.css";

type Props = { target: RatingTarget | null; mockError?: boolean; onClose: () => void; onSaved?: (movieId: number, value: number | null) => void };

// WF-06, WF-17 포스터형 PersonalRatingModal. 상세와 포스터형 카드가 같은 모달을 연다.
export function StarRatingModal({ target, mockError, onClose, onSaved }: Props) {
  const [busy, setBusy] = useState(false);
  return (
    <Modal open={target !== null} framed ratingFrame="star" busy={busy} title="내 별점" onClose={onClose}>
      {target && (
        <StarRatingBody
          key={`${target.movieId}-${target.rating}`}
          target={target}
          mockError={mockError}
          onBusy={setBusy}
          onCancel={onClose}
          onDone={(value) => {
            onSaved?.(target.movieId, value);
            onClose();
          }}
        />
      )}
    </Modal>
  );
}

function StarRatingBody({ target, mockError, onBusy, onCancel, onDone }: { target: RatingTarget; mockError?: boolean; onBusy: (busy: boolean) => void; onCancel: () => void; onDone: (value: number | null) => void }) {
  const [draft, setDraft] = useState<number | null>(target.rating);
  const [hover, setHover] = useState<number | null>(null);
  const groupRef = useRef<HTMLDivElement>(null);
  const { saving, error, save } = useRatingSave(target, { mockError, onBusy, onDone });
  const shown = hover ?? draft;
  const unchanged = draft === target.rating;

  // 방향키로 0.5점씩 움직이고, 선택된 반 별 버튼으로 포커스를 옮긴다.
  function onKeyDown(event: KeyboardEvent<HTMLDivElement>) {
    const step = event.key === "ArrowRight" || event.key === "ArrowUp" ? 0.5 : event.key === "ArrowLeft" || event.key === "ArrowDown" ? -0.5 : 0;
    if (!step) return;
    event.preventDefault();
    const next = Math.min(5, Math.max(0.5, (draft ?? 0) + step));
    setDraft(next);
    groupRef.current?.querySelector<HTMLButtonElement>(`[data-value="${next}"]`)?.focus();
  }

  return (
    <div className={styles.starBody}>
      <Poster title={target.title} posterUrl={target.posterUrl} genreIds={target.genreIds} sizes="90px" className={styles.poster} />
      <p className={styles.movieTitle} title={target.title}>{target.title}</p>
      <p className={styles.subtitle}>이 작품은 어떠셨나요?</p>
      <p className={styles.value} aria-live="polite">{shown === null ? "미평가" : `${formatRating(shown)} / 5.0`}</p>
      <div ref={groupRef} role="radiogroup" aria-label="내 별점" onKeyDown={onKeyDown} onMouseLeave={() => setHover(null)} className={styles.stars}>
        {[1, 2, 3, 4, 5].map((star) => (
          <span key={star} className="relative">
            <StarShape size={48} glyph fill={Math.max(0, Math.min(1, (shown ?? 0) - (star - 1)))} />
            {[star - 0.5, star].map((value) => (
              <button
                key={value}
                type="button"
                role="radio"
                data-value={value}
                aria-checked={draft === value}
                aria-label={`${formatRating(value)}점`}
                tabIndex={draft === value || (draft === null && value === 0.5) ? 0 : -1}
                disabled={saving}
                onMouseEnter={() => setHover(value)}
                onFocus={() => setHover(null)}
                onClick={() => setDraft(value)}
                className={`absolute inset-y-0 w-1/2 rounded focus-visible:outline-2 focus-visible:outline-accent ${value % 1 ? "left-0" : "right-0"}`}
              />
            ))}
          </span>
        ))}
      </div>
      <button type="button" disabled={saving || draft === null} onClick={() => { setDraft(null); setHover(null); }} className={styles.clear}>
        별점 지우기
      </button>
      {error && <p role="alert" className={styles.starError}>{error}</p>}
      <div className={styles.starActions}>
        <Button variant="secondary" disabled={saving} onClick={onCancel}>취소</Button>
        <Button disabled={saving || unchanged} onClick={() => save(draft)}>{saving ? "저장 중..." : "저장"}</Button>
      </div>
    </div>
  );
}
