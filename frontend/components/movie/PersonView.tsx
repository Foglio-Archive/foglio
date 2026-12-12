"use client";

import { useEffect, useState } from "react";
import { useRecordsVersion } from "@/components/archive/useWatched";
import { ArtistPortrait, FavoriteArtistButton, RoleBadges, roleLabel } from "@/components/taste/ArtistIdentity";
import { getPerson, getPersonMovies, type PersonDetail, type FilmographyItem } from "@/lib/api/people";
import { ApiError } from "@/lib/api/errors";
import { tasteErrorMessage } from "@/lib/api/taste";
import type { Page } from "@/lib/types/movie";
import { DiscoverShell } from "@/components/discover/DiscoverView";
import { MovieCard } from "@/components/discover/MovieCard";
import { Pagination } from "@/components/discover/CollectionControls";
import { EmptyState, ErrorState, Skeleton } from "@/components/ui/States";
import styles from "@/components/search/Search.module.css";
import tasteStyles from "@/components/taste/Taste.module.css";

// 모든 활동 역할을 표시하고 관람, 별점, 즐겨찾기 변경 시 상세와 작품을 함께 갱신한다.
export function PersonView({ id }: { id: number }) {
  const [page, setPage] = useState(1);
  const [role, setRole] = useState("all");
  const [watched, setWatched] = useState("all");
  const [attempt, setAttempt] = useState(0);
  const [result, setResult] = useState<{ key: string; person?: PersonDetail; movies?: Page<FilmographyItem>; missing?: boolean; error?: unknown } | null>(null);
  const version = useRecordsVersion();
  const key = JSON.stringify([id, page, role, watched, attempt, version]);
  useEffect(() => {
    const controller = new AbortController();
    Promise.all([getPerson(id, controller.signal), getPersonMovies(id, page, role, watched, controller.signal)]).then(
      ([person, movies]) => !controller.signal.aborted && setResult({ key, person, movies }),
      (error: unknown) => !controller.signal.aborted && setResult({ key, missing: error instanceof ApiError && error.status === 404, error }),
    );
    return () => controller.abort();
    // key가 조회 조건과 기록 버전을 모두 담는다.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key]);
  const current = result?.key === key ? result : null;
  const person = current?.person;
  return <DiscoverShell title={person?.name ?? "아티스트 필모그래피"} subtitle="아티스트의 작품 목록" backLabel="뒤로" historyBack>
    {!current ? <div role="status" aria-label="인물 정보 불러오는 중"><Skeleton className="h-48 motion-reduce:animate-none" /></div> : current.missing ? <EmptyState message="인물을 찾을 수 없어요." /> : current.error ? <ErrorState message={tasteErrorMessage(current.error, "인물 정보를 불러오지 못했어요.")} onRetry={() => setAttempt((value) => value + 1)} /> : person && current.movies && <>
      <div className={tasteStyles.personHeader}><div className={tasteStyles.personPortrait}><ArtistPortrait name={person.name} url={person.profile_url} sizes="128px" /></div><div>{person.original_name && <p className="mb-3 text-ink-muted">{person.original_name}</p>}<RoleBadges roles={person.roles} /></div><FavoriteArtistButton id={person.id} name={person.name} favorite={person.favorite} /></div>
      {person.biography && <details className={tasteStyles.personBio}><summary>아티스트 소개</summary><p>{person.biography}</p></details>}
      <div className={tasteStyles.personFilters}><label>활동 역할<select aria-label="필모그래피 역할" value={role} onChange={(event) => { setRole(event.target.value); setPage(1); }}><option value="all">전체</option>{person.available_roles.map((value) => <option key={value} value={value}>{roleLabel(value)}</option>)}</select></label><label>관람 여부<select aria-label="필모그래피 관람 여부" value={watched} onChange={(event) => { setWatched(event.target.value); setPage(1); }}><option value="all">전체</option><option value="yes">본 작품</option><option value="no">안 본 작품</option></select></label></div>
      {current.movies.truncated && <p role="status">조회 범위 제한</p>}
      {current.movies.items.length ? <ul className={styles.grid}>{current.movies.items.map((item) => <li key={item.movie.id}><MovieCard movie={item.movie} /></li>)}</ul> : <EmptyState message={person.roles.length ? "조건에 맞는 작품이 없어요." : "참여 작품이 없어요."} />}
      <Pagination page={current.movies.page} totalPages={current.movies.total_pages} hasNext={current.movies.has_next} onPage={setPage} />
    </>}
  </DiscoverShell>;
}
