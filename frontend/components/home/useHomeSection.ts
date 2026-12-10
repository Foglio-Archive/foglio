"use client";

import { useEffect, useState } from "react";

import { useRecordsVersion } from "@/components/archive/useWatched";
import { getHomeSection, type HomeOptions } from "@/lib/api/home";
import type { HomeSectionId, SectionPage } from "@/lib/types/movie";

type Result = { key: string; data: SectionPage | null; failed: boolean };

// 홈 섹션 하나를 따로 불러온다. 섹션마다 로딩과 오류를 독립으로 다루기 위해서다(API 설계 4-1).
// 응답은 요청 조건(key)과 함께 저장하고, 지금 조건과 key가 다르면 로딩으로 본다.
// 그래서 필터를 빠르게 바꿔도 늦게 온 이전 응답이 새 결과를 덮지 않는다.
export function useHomeSection(
  section: HomeSectionId,
  options: HomeOptions = {},
) {
  const [attempt, setAttempt] = useState(0);
  const [result, setResult] = useState<Result | null>(null);
  // 관람, 관심, 별점이 바뀌면 같은 조건으로 다시 받되, 받는 동안 지금 목록을 그대로 보여 준다.
  const version = useRecordsVersion();
  const { period, providerCodes, genreId, themeId } = options;
  const key = JSON.stringify([section, period, providerCodes, genreId, themeId, attempt]);

  useEffect(() => {
    let active = true;
    getHomeSection(section, { period, providerCodes, genreId, themeId }).then(
      (data) => active && setResult({ key, data, failed: false }),
      // 기록 변경 뒤 재조회만 실패하면 이전 목록을 유지한다.
      () => active && setResult((previous) => (previous?.key === key && previous.data ? previous : { key, data: null, failed: true })),
    );
    return () => {
      active = false;
    };
    // key가 section, period, providerCodes, genreId, themeId, attempt를 모두 담는다.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key, version]);

  const current = result?.key === key ? result : null;
  return {
    data: current?.data ?? null,
    loading: current === null,
    failed: current?.failed ?? false,
    retry: () => setAttempt((value) => value + 1),
  };
}
