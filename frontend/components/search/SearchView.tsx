"use client";

import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { type FormEvent, type ReactNode, useEffect, useId, useRef, useState } from "react";

import { Poster } from "@/components/movie/Poster";
import { EmptyState, ErrorState, Skeleton } from "@/components/ui/States";
import { mockSubscriptions, searchMovies, type SearchPage, type SearchQuery, type SearchScope, type SearchSort } from "@/lib/api/mock/search";
import type { MockState } from "@/lib/api/mock/home";
import { GENRES } from "@/lib/design/genres";
import { PROVIDERS } from "@/lib/design/providers";
import type { ProviderCode } from "@/lib/types/auth";
import type { MovieSummary } from "@/lib/types/movie";
import styles from "./Search.module.css";

const SORTS: { value: SearchSort; label: string }[] = [
  { value: "popular", label: "인기순" },
  { value: "rating", label: "평점순" },
  { value: "release_desc", label: "최신순" },
  { value: "release_asc", label: "오래된 순" },
];

// 조건을 모두 주소에 두어 상세에서 뒤로 왔을 때 같은 검색, 필터, 페이지로 돌아오게 한다.
function readQuery(params: URLSearchParams): SearchQuery {
  const list = (key: string) => (params.get(key) ?? "").split(",").filter(Boolean);
  const sort = params.get("sort") as SearchSort | null;
  return {
    q: params.get("q") ?? "",
    scope: params.get("scope") === "my_ott" ? "my_ott" : "all",
    genreIds: list("genre_ids").map(Number).filter((id) => GENRES.some((genre) => genre.id === id)),
    providerCodes: list("provider_codes").filter((code): code is ProviderCode => PROVIDERS.some((provider) => provider.code === code)),
    sort: SORTS.some((option) => option.value === sort) ? (sort as SearchSort) : "popular",
    page: Math.max(1, Number(params.get("page")) || 1),
  };
}

function writeQuery(query: SearchQuery, keep: URLSearchParams): string {
  const params = new URLSearchParams();
  if (query.q.trim()) params.set("q", query.q.trim());
  if (query.scope === "my_ott") params.set("scope", "my_ott");
  if (query.genreIds.length) params.set("genre_ids", query.genreIds.join(","));
  if (query.scope === "my_ott" && query.providerCodes.length) params.set("provider_codes", query.providerCodes.join(","));
  if (query.sort !== "popular") params.set("sort", query.sort);
  if (query.page > 1) params.set("page", String(query.page));
  // 확인용 mock 파라미터는 조건을 바꿔도 유지한다.
  for (const key of ["mock_state", "mock_subs"]) {
    const value = keep.get(key);
    if (value) params.set(key, value);
  }
  const text = params.toString();
  return text ? `?${text}` : "";
}

export function SearchView() {
  const router = useRouter();
  const pathname = usePathname();
  const params = useSearchParams();
  const query = readQuery(params);
  const queryKey = writeQuery(query, params);
  const mockState = (params.get("mock_state") as MockState | null) ?? "normal";
  const subscriptions = mockSubscriptions(params.get("mock_subs"));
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
    searchMovies(query, { mockState, subscriptions })
      .then((data) => alive && setResult({ key: queryKey, data }))
      .catch(() => alive && setResult({ key: queryKey, failed: true }));
    return () => {
      alive = false;
    };
    // queryKey가 조건 전체를 대표한다.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [queryKey, attempt]);

  // 검색, 필터, 정렬을 바꾸면 1페이지로 돌아간다(명세 WF-05).
  const update = (patch: Partial<SearchQuery>, keepPage = false) => {
    const next = { ...query, ...patch, page: keepPage ? (patch.page ?? query.page) : 1 };
    if (next.scope === "all") next.providerCodes = [];
    router.push(`${pathname}${writeQuery(next, params)}`, { scroll: keepPage });
  };

  const onSubmit = (event: FormEvent) => {
    event.preventDefault();
    update({ q: draft });
  };

  const current = result?.key === queryKey ? result : null;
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

      <div className={styles.filters} role="group" aria-label="탐색 필터">
        <button type="button" aria-pressed={query.scope === "all"} className={styles.chip} onClick={() => update({ scope: "all" })}>전체</button>
        <button type="button" aria-pressed={query.scope === "my_ott"} className={styles.chip} onClick={() => update({ scope: "my_ott" as SearchScope })}>내 OTT</button>
        <Dropdown label={query.genreIds.length ? `장르 ${query.genreIds.length}` : "장르"} active={query.genreIds.length > 0}>
          <fieldset className={styles.options}>
            <legend className="sr-only">장르 선택</legend>
            {GENRES.map((genre) => (
              <label key={genre.id} className={styles.option}>
                <input type="checkbox" checked={query.genreIds.includes(genre.id)} onChange={() => update({ genreIds: toggle(query.genreIds, genre.id) })} />
                {genre.name}
              </label>
            ))}
          </fieldset>
          {query.genreIds.length > 0 && <button type="button" className={styles.reset} onClick={() => update({ genreIds: [] })}>장르 선택 해제</button>}
        </Dropdown>
        <Dropdown label={query.providerCodes.length ? `OTT ${query.providerCodes.length}` : "OTT"} active={query.providerCodes.length > 0} disabled={query.scope !== "my_ott" || subscriptions.length === 0} disabledHint="내 OTT를 고르면 구독 중인 OTT로 좁힐 수 있어요">
          <fieldset className={styles.options}>
            <legend className="sr-only">구독 OTT 선택</legend>
            {PROVIDERS.filter((provider) => subscriptions.includes(provider.code)).map((provider) => (
              <label key={provider.code} className={styles.option}>
                <input type="checkbox" checked={query.providerCodes.includes(provider.code)} onChange={() => update({ providerCodes: toggle(query.providerCodes, provider.code) })} />
                {provider.name}
              </label>
            ))}
          </fieldset>
        </Dropdown>
        <Dropdown label={SORTS.find((option) => option.value === query.sort)?.label ?? "인기순"}>
          <div role="radiogroup" aria-label="정렬" className={styles.options}>
            {SORTS.map((option) => (
              <label key={option.value} className={styles.option}>
                <input type="radio" name="search-sort" checked={query.sort === option.value} onChange={() => update({ sort: option.value })} />
                {option.label}
              </label>
            ))}
          </div>
        </Dropdown>
      </div>

      {!current ? (
        <div role="status" aria-label="영화 목록 불러오는 중" className={styles.grid}>
          {Array.from({ length: 10 }, (_, index) => <Skeleton key={index} className={styles.skeleton} />)}
        </div>
      ) : current.failed ? (
        <ErrorState message="영화 목록을 불러오지 못했어요. 잠시 뒤 다시 시도해 주세요." onRetry={() => setAttempt((value) => value + 1)} />
      ) : data?.state === "no_subscriptions" ? (
        <EmptyState message="등록한 구독 OTT가 없어요. 개인 설정에서 구독 중인 OTT를 고르면 내 OTT로 탐색할 수 있어요." action={<Link href="/mypage/settings" className={styles.link}>구독 OTT 설정하기</Link>} />
      ) : data && data.items.length === 0 ? (
        <>
          <p className={styles.count}>검색 결과 0편</p>
          <EmptyState message={query.q ? `"${query.q}"에 맞는 영화가 없어요. 검색어나 필터를 바꿔 보세요.` : "조건에 맞는 영화가 없어요. 필터를 바꿔 보세요."} />
        </>
      ) : data ? (
        <>
          <p className={styles.count}>{query.q || query.genreIds.length || query.scope === "my_ott" ? "검색 결과" : "인기 영화"} {data.total.toLocaleString("ko-KR")}편</p>
          <ul className={styles.grid}>
            {data.items.map((movie) => <li key={movie.id}><SearchCard movie={movie} /></li>)}
          </ul>
          <Pagination page={data.page} totalPages={data.total_pages} onPage={(page) => update({ page }, true)} />
        </>
      ) : null}
    </div>
  );
}

function toggle<T>(list: T[], value: T): T[] {
  return list.includes(value) ? list.filter((item) => item !== value) : [...list, value];
}

// 카드 B안: 포스터, 제목, 개봉 연도, 평점만 둔다(명세 WF-05).
function SearchCard({ movie }: { movie: MovieSummary }) {
  const meta = [movie.release_year ? String(movie.release_year) : null, movie.rating !== null ? `★ ${movie.rating.toFixed(1)}` : null].filter(Boolean).join(" · ");
  return (
    <Link href={`/movies/${movie.id}`} className={styles.card}>
      <Poster title={movie.title} posterUrl={movie.poster_url} posterPath={movie.poster_path} genreIds={movie.genre_ids} sizes="(max-width: 1023px) 45vw, 232px" className={styles.poster} />
      <p className={styles.cardTitle} title={movie.title}>{movie.title}</p>
      {meta && <p className={styles.cardMeta}>{meta}</p>}
    </Link>
  );
}

function Pagination({ page, totalPages, onPage }: { page: number; totalPages: number; onPage: (page: number) => void }) {
  if (totalPages < 1) return null;
  // 현재 페이지를 가운데에 두고 최대 5개 번호를 보여 준다.
  const start = Math.max(1, Math.min(page - 2, totalPages - 4));
  const pages = Array.from({ length: Math.min(5, totalPages) }, (_, index) => start + index);
  return (
    <nav aria-label="페이지" className={styles.pagination}>
      <button type="button" aria-label="이전 페이지" disabled={page <= 1} onClick={() => onPage(page - 1)}>‹</button>
      {pages.map((value) => (
        <button key={value} type="button" aria-current={value === page ? "page" : undefined} aria-label={`${value}페이지`} onClick={() => onPage(value)} disabled={value === page}>{value}</button>
      ))}
      <button type="button" aria-label="다음 페이지" disabled={page >= totalPages} onClick={() => onPage(page + 1)}>›</button>
    </nav>
  );
}

// 필터 칩 모양의 열기 버튼과 아래로 펼쳐지는 선택 목록. 바깥을 누르거나 ESC를 누르면 닫힌다.
function Dropdown({ label, active = false, disabled = false, disabledHint, children }: { label: string; active?: boolean; disabled?: boolean; disabledHint?: string; children: ReactNode }) {
  const [open, setOpen] = useState(false);
  const rootRef = useRef<HTMLDivElement>(null);
  const panelId = useId();

  useEffect(() => {
    if (!open) return;
    const onPointer = (event: PointerEvent) => {
      if (!rootRef.current?.contains(event.target as Node)) setOpen(false);
    };
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") setOpen(false);
    };
    document.addEventListener("pointerdown", onPointer);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("pointerdown", onPointer);
      document.removeEventListener("keydown", onKey);
    };
  }, [open]);

  return (
    <div ref={rootRef} className={styles.dropdown}>
      <button type="button" className={`${styles.chip} ${active ? styles.chipActive : ""}`} aria-expanded={open} aria-controls={panelId} disabled={disabled} title={disabled ? disabledHint : undefined} onClick={() => setOpen((value) => !value)}>
        <span>{label}</span>
        <svg width="12" height="12" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M5 8h14l-7 9Z" /></svg>
      </button>
      {open && <div id={panelId} className={styles.panel}>{children}</div>}
    </div>
  );
}

