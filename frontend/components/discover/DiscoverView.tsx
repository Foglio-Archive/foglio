"use client";

import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { type ReactNode, useEffect, useState } from "react";
import { EmptyState, ErrorState, Skeleton } from "@/components/ui/States";
import { CURATIONS, DISCOVER_GENRES, SECTIONS, type DiscoverCollection, type DiscoverPage } from "@/lib/design/collections";
import { getDiscoverMovies } from "@/lib/api/discover";
import { useCatalog } from "@/lib/api/useCatalog";
import type { SearchQuery } from "@/lib/api/movies";
import type { SectionItem } from "@/lib/types/movie";
import { Pagination } from "./CollectionControls";
import { readQuery, SORTS, writeQuery } from "./collectionQuery";
import { MovieCard } from "./MovieCard";
import { MovieFilters } from "./MovieFilters";
import shared from "@/components/search/Search.module.css";
import styles from "./Discover.module.css";

const classes = { ...shared, ...styles };

// 모든 더보기 화면은 같은 머리말과 구분선을 사용한다.
// historyBack: 들어온 화면이 여러 곳인 페이지(인물)는 브라우저 기록으로 돌아가고, 기록이 없으면 backHref로 간다.
export function DiscoverShell({ title, subtitle, backHref = "/", backLabel = "홈", historyBack = false, children }: { title: string; subtitle: string; backHref?: string; backLabel?: string; historyBack?: boolean; children: ReactNode }) {
  return <section className={styles.page} aria-label={title}>
    {historyBack
      ? <button type="button" aria-label="뒤로가기" className={styles.back} onClick={() => { if (window.history.length > 1) window.history.back(); else window.location.assign(backHref); }}>‹ <span>{backLabel}</span></button>
      : <Link href={backHref} className={styles.back}>‹ <span>{backLabel}</span></Link>}
    <header className={styles.head}><h1 className={styles.title}>{title}</h1><p className={styles.subtitle}>{subtitle}</p></header>
    <div className={styles.divider} />
    {children}
  </section>;
}

// 추천 이유와 개봉일은 제목 아래 한 줄에서 읽을 수 있게 표시한다.
function movieMeta(movie: SectionItem, collection: DiscoverCollection): string {
  if ("section" in collection && collection.section === "taste") return movie.reason ?? "취향에 맞는 추천 작품";
  if ("section" in collection && collection.section === "upcoming" && movie.kr_release_date) {
    const today = new Date(Date.now() + 9 * 3600_000).toISOString().slice(0, 10);
    const days = Math.ceil((Date.parse(movie.kr_release_date) - Date.parse(today)) / 86400_000);
    return `${movie.kr_release_date.replaceAll("-", ".")} ${days > 0 ? `D-${days}` : days === 0 ? "D-DAY" : "개봉"}`;
  }
  return [movie.release_year, movie.rating !== null ? `★ ${movie.rating.toFixed(1)}` : null].filter(Boolean).join(", ");
}

export function DiscoverView({ collection }: { collection: DiscoverCollection }) {
  const router = useRouter();
  const pathname = usePathname();
  const params = useSearchParams();
  const section = "section" in collection ? SECTIONS[collection.section] : null;
  const genre = "genreId" in collection ? DISCOVER_GENRES.find((item) => item.id === collection.genreId) : null;
  const theme = "themeId" in collection ? CURATIONS.find((item) => item.id === collection.themeId) : null;
  const title = section?.title ?? (genre ? `${genre.name} 영화` : theme!.title);
  const subtitle = section?.subtitle ?? (genre ? `${genre.name} 장르에 해당하는 영화 목록` : theme!.description);
  const defaultSort = section?.sort ?? "popular";
  const query = readQuery(params, defaultSort);
  const queryKey = `${pathname}${writeQuery(query, params, defaultSort)}`;
  const catalog = useCatalog();
  const { subscriptions } = catalog;
  const [result, setResult] = useState<{ key: string; data?: DiscoverPage; failed?: boolean } | null>(null);
  const [attempt, setAttempt] = useState(0);
  const current = result?.key === `${queryKey}:${attempt}` ? result : null;

  // 이전 요청의 늦은 응답이 새 조건을 덮어쓰지 않도록 정리 시 결과 반영을 막는다.
  useEffect(() => {
    let alive = true;
    const key = `${queryKey}:${attempt}`;
    getDiscoverMovies(collection, query, params)
      .then((data) => alive && setResult({ key, data }))
      .catch(() => alive && setResult({ key, failed: true }));
    return () => { alive = false; };
    // 직렬화한 주소에 조회 조건 전체가 들어 있다.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [queryKey, attempt]);

  // 조건을 바꾸면 첫 페이지로, 페이지 이동은 화면 위로 돌아간다.
  const update = (patch: Partial<SearchQuery>, keepPage = false) => {
    const next = { ...query, ...patch, page: keepPage ? patch.page ?? query.page : 1 };
    // 전체: 필터 가능한 모든 OTT를 유지한다. 내 OTT: 구독하지 않은 OTT 선택은 뺀다.
    if (next.scope === "my_ott") next.providerCodes = next.providerCodes.filter((code) => subscriptions.includes(code));
    router.push(`${pathname}${writeQuery(next, params, defaultSort)}`, { scroll: keepPage });
  };
  const sorts = SORTS.map((sort) => ({ ...sort, label: sort.value === "popular" ? "추천순" : sort.value === "release_asc" && "section" in collection && collection.section === "upcoming" ? "개봉일순" : sort.label }));
  const data = current?.data;
  return <DiscoverShell title={title} subtitle={subtitle} backHref={theme ? "/discover/curation" : genre ? "/discover/genres" : "/"} backLabel={theme ? "키노의 영화 큐레이션" : genre ? "장르별 영화 탐색" : "홈"}>
    <fieldset disabled className="contents" title="홈 섹션은 서버에서 정한 조건과 순서로 표시돼요."><MovieFilters genres={catalog.genres} providers={catalog.providers} query={query} update={update} subscriptions={subscriptions} classes={classes} sorts={sorts} showProviderFilter={false} /></fieldset>
    {data?.truncated && <p role="status">조회 범위 제한: 일부 작품만 표시돼요.</p>}
    {!current ? <div role="status" aria-label="영화 목록 불러오는 중" className={styles.grid}>{Array.from({ length: 10 }, (_, index) => <Skeleton key={index} className={styles.skeleton} />)}</div>
      : current.failed ? <ErrorState message="영화 목록을 불러오지 못했어요. 잠시 뒤 다시 시도해 주세요." onRetry={() => setAttempt((value) => value + 1)} />
      : data?.state === "no_preferences" ? <EmptyState message="선호 장르나 아티스트를 등록하면 추천 작품을 볼 수 있어요." action={<Link href="/mypage/settings" className={shared.link}>취향 설정하기</Link>} />
      : data?.state === "no_subscriptions" || (genre && query.scope === "my_ott" && !catalog.loading && !catalog.failed && !subscriptions.length) ? <EmptyState message="등록한 구독 OTT가 없어요. 구독 중인 OTT를 설정해 주세요." action={<Link href="/mypage/settings" className={shared.link}>구독 OTT 설정하기</Link>} />
      : data ? <>
        <p className={styles.count}>{section?.count ?? (theme ? "추천 작품" : "전체 작품")} {data.total === null ? "" : `${data.total.toLocaleString("ko-KR")}편`}</p>
        {data.items.length ? <ul className={styles.grid}>{data.items.map((movie) => <li key={movie.id}><MovieCard movie={movie} classes={classes} meta={movieMeta(movie, collection)} /></li>)}</ul> : <EmptyState message="조건에 맞는 영화가 없어요. 필터를 바꿔 보세요." />}
        <Pagination page={data.page} totalPages={data.total_pages} hasNext={data.has_next} onPage={(page) => update({ page }, true)} classes={classes} />
      </> : null}
  </DiscoverShell>;
}
