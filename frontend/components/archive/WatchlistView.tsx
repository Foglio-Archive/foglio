"use client";

import Image from "next/image";
import Link from "next/link";
import { useEffect, useState } from "react";

import { Poster } from "@/components/movie/Poster";
import { ProviderLogo } from "@/components/home/ProviderLogo";
import { TasteSelect } from "@/components/taste/TasteSelect";
import { EmptyState, ErrorState, Skeleton } from "@/components/ui/States";
import { useToast } from "@/components/ui/Toast";
import { isApiError } from "@/lib/api/errors";
import { useCatalog } from "@/lib/api/useCatalog";
import { deleteWatchlist, getWatchlist, recordErrorMessage } from "@/lib/api/records";
import { PROVIDERS, ottLogoSrc } from "@/lib/design/providers";
import type { WatchlistItem, WatchlistPage, WatchlistQuery, WatchlistSort } from "@/lib/types/archive";
import type { ProviderCode } from "@/lib/types/auth";

import { useRecordsVersion } from "./useWatched";
import styles from "./Archive.module.css";
import tasteStyles from "@/components/taste/Taste.module.css";

const SORTS: { value: WatchlistSort; label: string }[] = [
  { value: "recent", label: "최근 담은 순" },
  { value: "title", label: "제목순" },
  { value: "rating", label: "TMDB 평점 높은 순" },
  { value: "release_desc", label: "최신 개봉순" },
];

// 홈, 상세와 같은 OTT 로고 원본을 쓴다.
const LOGO_CODES = new Set(["netflix", "disney_plus", "wavve", "apple_tv", "watcha", "tving", "coupang_play"]);

const providerName = (code: ProviderCode) => PROVIDERS.find((item) => item.code === code)?.name ?? code;

type Result = { key: string; pages: WatchlistPage[]; failed: unknown };

// 조건(범위, 정렬)과 불러온 페이지 수를 묶어 늦게 온 응답이 새 조건의 결과를 덮지 않게 한다.
// provider: 고른 구독 OTT 하나(없으면 전체). 구독 OTT 필터는 scope=my_ott + provider_codes로 보낸다.
function useWatchlist(provider: ProviderCode | null, sort: WatchlistSort) {
  const scope: WatchlistQuery["scope"] = provider ? "my_ott" : "all";
  const version = useRecordsVersion();
  const [attempt, setAttempt] = useState(0);
  const [pageCount, setPageCount] = useState(1);
  const [result, setResult] = useState<Result | null>(null);
  const base = JSON.stringify([provider, sort]);
  const key = JSON.stringify([base, version, attempt, pageCount]);

  useEffect(() => {
    const controller = new AbortController();
    // 더 보기로 늘린 페이지까지 다시 받아 변경 뒤에도 같은 범위를 유지한다.
    Promise.all(Array.from({ length: pageCount }, (_, index) => getWatchlist({ scope, sort, page: index + 1, providerCodes: provider ? [provider] : [] }, controller.signal))).then(
      (pages) => setResult({ key, pages, failed: null }),
      (error: unknown) => !controller.signal.aborted && setResult({ key, pages: [], failed: error }),
    );
    return () => controller.abort();
    // key가 provider, sort, version, attempt, pageCount를 모두 담는다.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key]);

  const fresh = result?.key === key;
  // 같은 조건의 재조회 중에는 직전 목록을 유지하고, 조건이 바뀌면 로딩으로 본다.
  const sameBase = result !== null && JSON.parse(result.key)[0] === base;
  const pages = sameBase && result.pages.length ? result.pages : null;
  return {
    pages,
    error: fresh ? result.failed : null,
    loading: !pages && !(fresh && result.failed),
    retry: () => setAttempt((value) => value + 1),
    more: () => setPageCount((value) => value + 1),
    reset: () => setPageCount(1),
  };
}

// 작품별 OTT 상태. 있음은 로고, 없음과 확인 실패는 문구로 구분한다.
function Providers({ item }: { item: WatchlistItem }) {
  if (item.providers_status === "unavailable") return <p className={styles.posterMeta}>OTT 정보를 확인할 수 없어요.</p>;
  if (item.providers_status === "empty" || item.providers.length === 0) return <p className={styles.posterMeta}>국내 시청 가능한 OTT가 없어요.</p>;
  const label = item.providers.map((provider) => `${provider.name}${provider.subscribed ? "(내 구독)" : ""}`).join(", ");
  return (
    <ul aria-label={`시청 가능한 OTT: ${label}`} title={label} className="mt-[5px] flex h-[23px] items-center gap-1.5 overflow-hidden">
      {item.providers.slice(0, 4).map((provider) => {
        const logo = provider.code && LOGO_CODES.has(provider.code) ? ottLogoSrc(provider.code) : provider.logo_url;
        return (
          <li key={provider.provider_id} className={`flex h-[23px] shrink-0 items-center rounded px-1 ${provider.subscribed ? "ring-1 ring-accent" : ""}`}>
            {logo ? <Image src={logo} alt="" width={34} height={21} className="h-[19px] w-auto object-contain" /> : <span className="text-xs text-ink-muted">{provider.name}</span>}
          </li>
        );
      })}
      {item.providers.length > 4 && <li className="text-sm text-ink-muted">+{item.providers.length - 4}</li>}
    </ul>
  );
}

// 포스터, 개봉 연도, 평점과 OTT 정보를 같은 작품 카드 안에 모은다.
function WatchlistCard({ item, busy, onRemove }: { item: WatchlistItem; busy: boolean; onRemove: () => void }) {
  const { movie } = item;
  return (
    <li className={styles.posterCard}>
      <Link href={`/movies/${movie.id}`} className={styles.posterLink}>
        <Poster title={movie.title} posterUrl={movie.poster_url} posterPath={movie.poster_path} genreIds={movie.genre_ids} sizes="(max-width: 1023px) 50vw, 243px" className={styles.posterImage} />
        <p title={movie.title} className={`${styles.posterTitle} ${tasteStyles.watchlistTitle}`}>{movie.title}</p>
        <p className={styles.posterMeta}>{movie.release_year}{movie.release_year !== null && movie.rating !== null && " / "}{movie.rating !== null && <span aria-label={`평점 ${movie.rating.toFixed(1)}`}>★ {movie.rating.toFixed(1)}</span>}</p>
      </Link>
      <Providers item={item} />
      <div className={tasteStyles.watchlistActions}><button type="button" disabled={busy} onClick={onRemove} aria-label={`${movie.title} 보고 싶은 목록에서 빼기`} className="disabled:cursor-wait disabled:opacity-60">{busy ? "빼는 중..." : "북마크 해제"}</button><Link href={`/movies/${movie.id}`} aria-label={`${movie.title} 상세 보기`}>상세 보기</Link></div>
    </li>
  );
}

// WF-15 보고 싶은 목록. 티켓 컬렉션과 같은 머리말, 보기 전환, 정렬, 포스터 카드 구성을 쓴다.
export function WatchlistView() {
  const show = useToast();
  const catalog = useCatalog();
  const [provider, setProvider] = useState<ProviderCode | null>(null);
  const [sort, setSort] = useState<WatchlistSort>("recent");
  const [removing, setRemoving] = useState<number | null>(null);
  const { pages, error, loading, retry, more, reset } = useWatchlist(provider, sort);
  const last = pages?.[pages.length - 1] ?? null;
  const items = pages?.flatMap((page) => page.items) ?? [];
  const truncated = pages?.some((page) => page.truncated) ?? false;
  const total = last?.total ?? null;

  // 서버가 삭제를 성공으로 응답한 뒤 목록을 다시 받는다. 실패하면 카드를 그대로 둔다.
  async function remove(movieId: number) {
    setRemoving(movieId);
    try {
      await deleteWatchlist(movieId);
      show("보고 싶은 목록에서 뺐어요.");
    } catch (caught) {
      show(recordErrorMessage(caught, "보고 싶은 목록을 바꾸지 못했어요. 다시 시도해 주세요."), "error");
    } finally {
      setRemoving(null);
    }
  }

  const subtitle = loading ? "보고 싶은 목록을 불러오는 중" : total !== null ? `언젠가 볼 영화를 모아두세요. 총 ${total}편` : pages ? `언젠가 볼 영화를 모아두세요. ${items.length}편 이상` : "보고 싶은 목록을 확인해 주세요";
  // 전체 장애(502, 503)와 그 밖의 오류를 다른 문구로 안내한다.
  const errorMessage = isApiError(error) && (error.status === 502 || error.status === 503)
    ? "OTT 정보를 확인하는 서비스가 잠시 응답하지 않아요. 잠시 후 다시 시도해 주세요."
    : "보고 싶은 목록을 불러오지 못했어요.";

  return (
    <section className={tasteStyles.page} aria-labelledby="watchlist-title">
      <header className={tasteStyles.header}>
        <h1 id="watchlist-title">보고 싶은 목록</h1>
        <p>{subtitle}</p>
        <div className={`${tasteStyles.toolbar} ${tasteStyles.watchlistTools}`}>
          <div role="group" aria-label="OTT 범위" className={`${tasteStyles.tabs} ${tasteStyles.watchlistScope}`}>
            <button type="button" aria-pressed={provider === null} onClick={() => { setProvider(null); reset(); }}>전체</button>
            {catalog.subscriptions.map((code) => (
              <button key={code} type="button" aria-pressed={provider === code} title={providerName(code)} aria-label={`${providerName(code)}에서 볼 수 있는 작품만 보기`} className={tasteStyles.providerChip} onClick={() => { setProvider(provider === code ? null : code); reset(); }}>
                <ProviderLogo code={code} />
              </button>
            ))}
          </div>
          <div className={tasteStyles.watchlistSort}>
            <TasteSelect label="정렬" value={sort} options={SORTS} onChange={(value) => { setSort(value as WatchlistSort); reset(); }} />
          </div>
        </div>
      </header>

      {truncated && pages && <p role="status" className="mt-4 text-ink-muted">일부 작품의 OTT 정보를 확인하지 못해 목록이 일부만 보여요. <button type="button" onClick={retry} className="text-accent underline underline-offset-4">다시 확인</button></p>}

      {loading ? (
        <div role="status" aria-label="보고 싶은 목록 불러오는 중" className={tasteStyles.watchlistGrid}>
          {Array.from({ length: 4 }, (_, index) => <Skeleton key={index} className="aspect-[242.578/339.609] w-full motion-reduce:animate-none" />)}
        </div>
      ) : error && !pages ? (
        <div className={tasteStyles.state}><ErrorState message={errorMessage} onRetry={retry} /></div>
      ) : items.length === 0 ? (
        <div className={tasteStyles.state}>
          <EmptyState message={provider ? `${providerName(provider)}에서 볼 수 있는 담아 둔 작품이 없어요.` : "아직 담아 둔 작품이 없어요."} action={<Link href="/search" className="text-accent underline underline-offset-4">영화 탐색하기</Link>} />
        </div>
      ) : (
        <>
          <ul className={tasteStyles.watchlistGrid}>
            {items.map((item) => <WatchlistCard key={item.movie.id} item={item} busy={removing === item.movie.id} onRemove={() => remove(item.movie.id)} />)}
          </ul>
          {last?.has_next && <div className="mt-8 flex justify-center"><button type="button" onClick={more} className={styles.posterRating} style={{ width: "auto", paddingInline: 32 }}>더 보기</button></div>}
        </>
      )}
    </section>
  );
}
