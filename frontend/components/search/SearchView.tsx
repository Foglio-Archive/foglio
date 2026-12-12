"use client";

import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { type FormEvent, useEffect, useState } from "react";

import { readQuery, writeQuery } from "@/components/discover/collectionQuery";
import { MovieFilters } from "@/components/discover/MovieFilters";
import { MovieCard } from "@/components/discover/MovieCard";
import { Pagination } from "@/components/discover/CollectionControls";
import { EmptyState, ErrorState, Skeleton } from "@/components/ui/States";
import { searchMovies, type SearchPage, type SearchQuery } from "@/lib/api/movies";
import { useCatalog } from "@/lib/api/useCatalog";
import styles from "./Search.module.css";


// 검색어가 없으면 정렬에 맞는 목록 제목을 쓴다.
const LIST_TITLES: Record<SearchQuery["sort"], string> = { popular: "인기 영화", rating: "평점 높은 영화", release_desc: "최신 영화", release_asc: "오래된 영화" };

export function SearchView() {
  const router = useRouter();
  const pathname = usePathname();
  const params = useSearchParams();
  const query = readQuery(params);
  const queryKey = writeQuery(query, params);
  const catalog = useCatalog();
  const { subscriptions } = catalog;
  const [draft, setDraft] = useState(query.q);
  const [result, setResult] = useState<{ key: string; data?: SearchPage; failed?: boolean } | null>(null);
  const [attempt, setAttempt] = useState(0);

  // 주소의 검색어가 바뀌면(뒤로 가기 포함) 입력칸도 맞춘다.
  const [syncedQ, setSyncedQ] = useState(query.q);
  if (syncedQ !== query.q) {
    setSyncedQ(query.q);
    setDraft(query.q);
  }

  useEffect(() => {
    let alive = true;
    searchMovies(query)
      .then((data) => alive && setResult({ key: `${queryKey}:${attempt}`, data }))
      .catch(() => alive && setResult({ key: `${queryKey}:${attempt}`, failed: true }));
    return () => {
      alive = false;
    };
    // queryKey가 조건 전체를 대표한다.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [queryKey, attempt]);

  // 검색, 필터, 정렬을 바꾸면 1페이지로 돌아간다(명세 WF-05).
  const update = (patch: Partial<SearchQuery>, keepPage = false) => {
    const next = { ...query, ...patch, page: keepPage ? (patch.page ?? query.page) : 1 };
    // 전체: 필터 가능한 모든 OTT를 유지한다. 내 OTT: 구독하지 않은 OTT 선택은 뺀다.
    if (next.scope === "my_ott") next.providerCodes = next.providerCodes.filter((code) => subscriptions.includes(code));
    router.push(`${pathname}${writeQuery(next, params)}`, { scroll: keepPage });
  };

  const hasFilters = query.scope === "my_ott" || query.genreIds.length > 0 || query.providerCodes.length > 0 || query.sort !== "popular";

  const onSubmit = (event: FormEvent) => {
    event.preventDefault();
    update({ q: draft });
  };

  const current = result?.key === `${queryKey}:${attempt}` ? result : null;
  const data = current?.data;

  return (
    <div className={styles.page}>
      <header className={styles.head}>
        <h1 className={styles.title}>영화 탐색</h1>
        <p className={styles.subtitle}>새로운 영화를 발견해 보세요.</p>
      </header>

      <form role="search" className={styles.searchBox} onSubmit={onSubmit}>
        <label htmlFor="movie-search" className="sr-only">영화 제목으로 검색</label>
        <input id="movie-search" type="search" value={draft} maxLength={100} onChange={(event) => setDraft(event.target.value)} placeholder="영화 제목으로 검색" className={styles.searchInput} />
        <button type="submit" className={styles.searchButton}>검색</button>
      </form>

      <MovieFilters genres={catalog.genres} providers={catalog.providers} query={query} update={update} subscriptions={subscriptions} />

      {catalog.failed && <ErrorState message="필터 정보를 불러오지 못했어요." onRetry={catalog.retry} />}
      {data?.truncated && <p role="status">조회 범위 제한: 일부 작품만 표시돼요.</p>}
      {!current || (query.scope === "my_ott" && catalog.loading) ? (
        <div role="status" aria-label="영화 목록 불러오는 중" className={styles.grid}>
          {Array.from({ length: 10 }, (_, index) => <Skeleton key={index} className={styles.skeleton} />)}
        </div>
      ) : current.failed ? (
        <ErrorState message="영화 목록을 불러오지 못했어요. 잠시 뒤 다시 시도해 주세요." onRetry={() => setAttempt((value) => value + 1)} />
      ) : query.scope === "my_ott" && !catalog.failed && subscriptions.length === 0 ? (
        <EmptyState message="등록한 구독 OTT가 없어요. 개인 설정에서 구독 중인 OTT를 고르면 내 OTT로 탐색할 수 있어요." action={<Link href="/mypage/settings" className={styles.link}>구독 OTT 설정하기</Link>} />
      ) : data && data.items.length === 0 ? (
        <>
          <p className={styles.count}>{data.total === 0 ? "검색 결과 0편" : "이 페이지에 표시할 영화가 없어요."}</p>
          {/* Figma WF-05 No Results: 필터가 걸려 있을 때만 검색어는 두고 필터와 정렬을 처음 값으로 돌리는 버튼을 보여 준다. */}
          <EmptyState
            message={query.q ? `"${query.q}"에 맞는 영화가 없어요. 검색어나 필터를 바꿔 보세요.` : "조건에 맞는 영화가 없어요. 필터를 바꿔 보세요."}
            action={hasFilters ? <button type="button" className={styles.link} onClick={() => update({ scope: "all", genreIds: [], providerCodes: [], sort: "popular" })}>필터 초기화</button> : undefined}
          />
        </>
      ) : data ? (
        <>
          <h2 className={styles.count}><span className={styles.countTitle}>{query.q ? "검색 결과" : LIST_TITLES[query.sort]}</span>{data.total !== null && <span className={styles.countNumber}>{data.total.toLocaleString("ko-KR")}편</span>}</h2>
          <ul className={styles.grid}>
            {data.items.map((movie) => <li key={movie.id}><MovieCard movie={movie} /></li>)}
          </ul>
          <Pagination page={data.page} totalPages={data.total_pages} hasNext={data.has_next} onPage={(page) => update({ page }, true)} />
        </>
      ) : null}
    </div>
  );
}

