"use client";

import { useEffect, useState } from "react";

import { getHomeSection, type MockState } from "@/lib/api/mock/home";
import type { ProviderCode } from "@/lib/types/auth";
import type { HomeSectionId, SectionPage } from "@/lib/types/movie";

type Result = { key: string; data: SectionPage | null; failed: boolean };

// 홈 섹션 하나를 따로 불러온다. 섹션마다 로딩과 오류를 독립으로 다루기 위해서다(API 설계 4-1).
// 응답은 요청 조건(key)과 함께 저장하고, 지금 조건과 key가 다르면 로딩으로 본다.
// 그래서 필터를 빠르게 바꿔도 늦게 온 이전 응답이 새 결과를 덮지 않는다.
export function useHomeSection(
  section: HomeSectionId,
  options: { period?: "day" | "week"; providerCodes?: ProviderCode[]; mockState?: MockState } = {},
) {
  const [attempt, setAttempt] = useState(0);
  const [result, setResult] = useState<Result | null>(null);
  const { period, providerCodes, mockState } = options;
  const key = JSON.stringify([section, period, providerCodes, mockState, attempt]);

  useEffect(() => {
    let active = true;
    getHomeSection(section, { period, providerCodes, mockState }).then(
      (data) => active && setResult({ key, data, failed: false }),
      () => active && setResult({ key, data: null, failed: true }),
    );
    return () => {
      active = false;
    };
    // key가 section, period, providerCodes, mockState, attempt를 모두 담는다.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key]);

  const current = result?.key === key ? result : null;
  return {
    data: current?.data ?? null,
    loading: current === null,
    failed: current?.failed ?? false,
    retry: () => setAttempt((value) => value + 1),
  };
}
