"use client";

import { useEffect, useState } from "react";
import { useRecordsVersion } from "@/components/archive/useWatched";
import { getArtists, getTasteReport } from "@/lib/api/taste";
import type { ArtistPage, ArtistRole, ArtistSort, TasteReport } from "@/lib/types/taste";

type Result<T> = { key: string; base: string; data: T | null; error: unknown };

// 기간과 기록 버전을 함께 구분해 늦게 온 이전 기간의 응답을 버린다.
export function useTasteReport(year: number | null) {
  const version = useRecordsVersion();
  const [attempt, setAttempt] = useState(0);
  const [result, setResult] = useState<Result<TasteReport> | null>(null);
  const base = String(year);
  const key = JSON.stringify([year, version, attempt]);
  useEffect(() => {
    const controller = new AbortController();
    getTasteReport(year, controller.signal).then(
      (data) => !controller.signal.aborted && setResult({ key, base, data, error: null }),
      (error: unknown) => !controller.signal.aborted && setResult({ key, base, data: null, error }),
    );
    return () => controller.abort();
    // key가 기간, 버전, 재시도 조건을 모두 담는다.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key]);
  const current = result?.base === base ? result : null;
  const fresh = current?.key === key;
  return { data: current?.data ?? null, error: fresh ? current?.error : null, loading: !fresh, retry: () => setAttempt((value) => value + 1) };
}

// 역할별 서버 페이지를 이어 받고, 변경 후에는 열어 둔 범위 전체를 재조회한다.
export function useArtists(role: ArtistRole, sort: ArtistSort) {
  const version = useRecordsVersion();
  const [attempt, setAttempt] = useState(0);
  const [pageCount, setPageCount] = useState(1);
  const [result, setResult] = useState<Result<ArtistPage[]> | null>(null);
  const base = JSON.stringify([role, sort]);
  const key = JSON.stringify([base, version, attempt, pageCount]);
  useEffect(() => {
    const controller = new AbortController();
    Promise.all(Array.from({ length: pageCount }, (_, index) => getArtists(role, sort, index + 1, controller.signal))).then(
      (data) => !controller.signal.aborted && setResult({ key, base, data, error: null }),
      (error: unknown) => !controller.signal.aborted && setResult({ key, base, data: null, error }),
    );
    return () => controller.abort();
    // key가 역할, 정렬, 버전, 페이지 범위를 모두 담는다.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key]);
  const current = result?.base === base ? result : null;
  const fresh = current?.key === key;
  return {
    pages: current?.data ?? null, error: fresh ? current?.error : null, loading: !fresh,
    retry: () => setAttempt((value) => value + 1), more: () => setPageCount((value) => value + 1), reset: () => setPageCount(1),
  };
}
