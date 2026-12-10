"use client";

import { useEffect, useState, useSyncExternalStore } from "react";

import { getRecordsVersion, getWatched, subscribeRecords } from "@/lib/api/records";
import type { WatchedPage, WatchedSort } from "@/lib/types/archive";

type Result = { key: string; data: WatchedPage | null; failed: boolean };

// 관람, 관심, 별점이 바뀔 때마다 버전이 올라간다. 화면은 이 값으로 다시 조회한다.
export function useRecordsVersion() {
  return useSyncExternalStore(subscribeRecords, getRecordsVersion, getRecordsVersion);
}

// 아카이브와 컬렉션이 같은 GET /api/me/watched를 쓴다. 재조회 중에는 직전 목록을 유지해 깜빡임을 줄인다.
export function useWatched(sort: WatchedSort) {
  const version = useRecordsVersion();
  const [attempt, setAttempt] = useState(0);
  const [result, setResult] = useState<Result | null>(null);
  const key = JSON.stringify([sort, version, attempt]);

  useEffect(() => {
    const controller = new AbortController();
    getWatched(sort, controller.signal).then(
      (data) => setResult({ key, data, failed: false }),
      () => !controller.signal.aborted && setResult({ key, data: null, failed: true }),
    );
    return () => controller.abort();
    // key가 sort, version, attempt를 모두 담는다.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key]);

  const fresh = result?.key === key;
  return {
    data: result?.data ?? null,
    failed: Boolean(result?.failed && fresh),
    loading: !result?.data && !(result?.failed && fresh),
    retry: () => setAttempt((value) => value + 1),
  };
}
