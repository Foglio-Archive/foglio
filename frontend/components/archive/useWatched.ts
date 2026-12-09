"use client";

import { useEffect, useState, useSyncExternalStore } from "react";

import type { MockState } from "@/lib/api/mock/home";
import { getArchiveVersion, getWatched, subscribeArchive } from "@/lib/api/mock/archive";
import type { WatchedPage, WatchedSort } from "@/lib/types/archive";

type Result = { key: string; data: WatchedPage | null; failed: boolean };

// 관람 기록 저장소가 바뀔 때마다 버전이 올라간다. 화면은 이 값으로 다시 조회한다.
export function useArchiveVersion() {
  return useSyncExternalStore(subscribeArchive, getArchiveVersion, () => -1);
}

// 아카이브와 컬렉션이 같은 GET /api/me/watched를 쓴다. 재조회 중에는 직전 목록을 유지해 깜빡임을 줄인다.
export function useWatched(sort: WatchedSort, mockState: MockState) {
  const version = useArchiveVersion();
  const [attempt, setAttempt] = useState(0);
  const [result, setResult] = useState<Result | null>(null);
  const key = JSON.stringify([sort, mockState, version, attempt]);

  useEffect(() => {
    // 서버 렌더링 값(-1)으로는 조회하지 않고 브라우저 저장소를 읽은 뒤 조회한다.
    if (version < 0) return;
    let active = true;
    getWatched({ sort, mockState }).then(
      (data) => active && setResult({ key, data, failed: false }),
      () => active && setResult({ key, data: null, failed: true }),
    );
    return () => {
      active = false;
    };
    // key가 sort, mockState, version, attempt를 모두 담는다.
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
