"use client";

import { useState } from "react";

import { useToast } from "@/components/ui/Toast";
import { recordErrorMessage, refreshOnConflict, saveRating } from "@/lib/api/records";

export type RatingTarget = {
  movieId: number;
  title: string;
  posterUrl: string | null;
  genreIds: number[];
  rating: number | null;
};

// 두 별점 모달이 함께 쓰는 저장 흐름. 임시 값은 저장 성공 때만 확정하고, 실패하면 팝업과 임시 값을 그대로 둔다.
// 등록, 수정은 PUT에 JSON 숫자만 보내고, 지우기는 DELETE로만 한다(0이나 null을 보내지 않음).
export function useRatingSave(target: RatingTarget, options: { onBusy: (busy: boolean) => void; onDone: (value: number | null) => void }) {
  const show = useToast();
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function save(value: number | null) {
    if (saving) return;
    setSaving(true);
    setError(null);
    options.onBusy(true);
    try {
      await saveRating(target.movieId, value);
      show(value === null ? "별점을 지웠어요." : "별점을 저장했어요.");
      options.onDone(value);
    } catch (caught) {
      setError(recordErrorMessage(caught, "별점을 저장하지 못했어요. 잠시 후 다시 시도해 주세요."));
      refreshOnConflict(caught);
    } finally {
      setSaving(false);
      options.onBusy(false);
    }
  }

  return { saving, error, save };
}

// 별점 팝업 썸네일도 목록과 같은 포스터를 쓰도록 TMDB 상대 경로를 완성 주소로 바꾼다.
export function posterSource(movie: { poster_url: string | null; poster_path?: string | null }): string | null {
  return movie.poster_path ? `https://image.tmdb.org/t/p/w500${movie.poster_path}` : movie.poster_url;
}
