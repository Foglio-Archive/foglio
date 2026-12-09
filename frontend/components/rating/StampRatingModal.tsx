"use client";

import { useId, useState } from "react";

import { Button } from "@/components/ui/Button";
import { Modal } from "@/components/ui/Modal";
import { isValidRating } from "@/lib/api/mock/archive";

import { RatingStamp } from "./RatingStamp";
import { formatRating } from "./Stars";
import { useRatingSave, type RatingTarget } from "./useRatingDraft";
import styles from "./RatingModal.module.css";

type Props = { target: RatingTarget | null; mockError?: boolean; onClose: () => void; onSaved?: (movieId: number, value: number | null) => void };

// WF-17 티켓형 숫자 입력 팝업. 도장 들기 모드에서 고른 티켓의 별점을 숫자로 받는다.
export function StampRatingModal({ target, mockError, onClose, onSaved }: Props) {
  const [busy, setBusy] = useState(false);
  return (
    <Modal open={target !== null} framed ratingFrame="stamp" busy={busy} title="도장에 별점 입력" onClose={onClose}>
      {target && (
        <StampRatingBody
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

// 빈 입력은 미평가를 뜻한다. 기존 별점이 있을 때 비우고 저장하면 별점을 지운다.
function parse(text: string): { value: number | null; valid: boolean } {
  const trimmed = text.trim();
  if (!trimmed) return { value: null, valid: true };
  const value = Number(trimmed);
  return { value, valid: isValidRating(value) };
}

function StampRatingBody({ target, mockError, onBusy, onCancel, onDone }: { target: RatingTarget; mockError?: boolean; onBusy: (busy: boolean) => void; onCancel: () => void; onDone: (value: number | null) => void }) {
  const [text, setText] = useState(target.rating === null ? "" : formatRating(target.rating));
  const inputId = useId();
  const hintId = useId();
  const { saving, error, save } = useRatingSave(target, { mockError, onBusy, onDone });
  const { value, valid } = parse(text);
  const unchanged = valid && value === target.rating;
  const clearing = valid && value === null && target.rating !== null;

  return (
    <form
      className={styles.stampBody}
      onSubmit={(event) => {
        event.preventDefault();
        if (valid && !unchanged) save(value);
      }}
    >
      <p className={styles.stampTitle} title={target.title}>{target.title}</p>
      <RatingStamp value={valid ? value : null} size={142} upright className={styles.preview} />
      <label htmlFor={inputId} className={styles.inputLabel}>내 별점<span className="sr-only">, 별점 숫자</span></label>
      <div className={styles.inputRow}>
        <input
          id={inputId}
          type="number"
          inputMode="decimal"
          min={0.5}
          max={5}
          step={0.5}
          placeholder="4.5"
          value={text}
          disabled={saving}
          aria-label="별점 숫자"
          aria-invalid={!valid}
          aria-describedby={hintId}
          onChange={(event) => setText(event.target.value)}
          className={styles.input}
        />
        <span>/ 5.0</span>
      </div>
      <p id={hintId} role={valid ? undefined : "alert"} className={styles.hint}>
        {!valid ? "0.5부터 5.0까지 0.5 단위로 입력해 주세요." : clearing ? "저장하면 별점이 지워져요." : "0.5 단위, 0.5 ~ 5.0"}
      </p>
      <button type="button" disabled={saving || text === ""} onClick={() => setText("")} className={styles.stampClear}>
        별점 지우기
      </button>
      {error && <p role="alert" className={styles.stampError}>{error}</p>}
      <div className={styles.stampActions}>
        <Button variant="secondary" disabled={saving} onClick={onCancel}>취소</Button>
        <Button type="submit" disabled={saving || !valid || unchanged}>{saving ? "찍는 중..." : "도장 찍기"}</Button>
      </div>
    </form>
  );
}
