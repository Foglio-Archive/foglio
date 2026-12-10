"use client";

import { useEffect, useState } from "react";
import { getPerson, getPersonMovies, type PersonDetail, type FilmographyItem } from "@/lib/api/people";
import { ApiError } from "@/lib/api/errors";
import type { Page } from "@/lib/types/movie";
import { DiscoverShell } from "@/components/discover/DiscoverView";
import { MovieCard } from "@/components/discover/MovieCard";
import { Pagination } from "@/components/discover/CollectionControls";
import { EmptyState, ErrorState, Skeleton } from "@/components/ui/States";
import styles from "@/components/search/Search.module.css";

// 상세에서 연결한 실제 인물 ID로 작품을 조회하며 빈 목록과 장애를 구분한다.
export function PersonView({ id }: { id: number }) {
  const [page, setPage] = useState(1);
  const [attempt, setAttempt] = useState(0);
  const [result, setResult] = useState<{ key: string; person?: PersonDetail; movies?: Page<FilmographyItem>; missing?: boolean; failed?: boolean } | null>(null);
  const key = `${id}:${page}:${attempt}`;
  useEffect(() => {
    let active = true;
    Promise.all([getPerson(id), getPersonMovies(id, page)]).then(
      ([person, movies]) => active && setResult({ key, person, movies }),
      (error: unknown) => active && setResult({ key, missing: error instanceof ApiError && error.status === 404, failed: true }),
    );
    return () => { active = false; };
    // 요청 식별자에 인물, 페이지, 재시도 횟수를 함께 둔다.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key]);
  const current = result?.key === key ? result : null;
  return <DiscoverShell title={current?.person?.name ?? "아티스트 필모그래피"} subtitle={current?.person?.biography ?? "아티스트의 작품 목록"}>
    {!current ? <Skeleton className="h-48" /> : current.missing ? <EmptyState message="인물을 찾을 수 없어요." /> : current.failed ? <ErrorState message="인물 정보를 불러오지 못했어요." onRetry={() => setAttempt((value) => value + 1)} /> : current.movies && <>
      {current.movies.truncated && <p role="status">조회 범위 제한</p>}
      {current.movies.items.length ? <ul className={styles.grid}>{current.movies.items.map((item) => <li key={item.movie.id}><MovieCard movie={item.movie} /></li>)}</ul> : <EmptyState message="등록된 작품이 없어요." />}
      <Pagination page={current.movies.page} totalPages={current.movies.total_pages} hasNext={current.movies.has_next} onPage={setPage} />
    </>}
  </DiscoverShell>;
}
