"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useEffect, useId, useRef, useState } from "react";

import { Pagination } from "@/components/discover/CollectionControls";
import { Poster } from "@/components/movie/Poster";
import { RatingStamp } from "@/components/rating/RatingStamp";
import { StampRatingModal } from "@/components/rating/StampRatingModal";
import { StarRatingModal } from "@/components/rating/StarRatingModal";
import { formatRating, StarShape } from "@/components/rating/Stars";
import { posterSource, type RatingTarget } from "@/components/rating/useRatingDraft";
import { EmptyState, ErrorState, Skeleton } from "@/components/ui/States";
import type { WatchedItem, WatchedPage, WatchedSort } from "@/lib/types/archive";

import { Ticket } from "./Ticket";
import { useWatched } from "./useWatched";
import styles from "./Archive.module.css";

type View = "ticket" | "poster";

const SORTS: { value: WatchedSort; label: string }[] = [
  { value: "recent", label: "최근 관람순" },
  { value: "oldest", label: "오래된 관람순" },
  { value: "personal_rating", label: "내 별점 높은 순" },
  { value: "tmdb_rating", label: "TMDB 평점 높은 순" },
];

// 두 평가 입력 방식이 같은 영화 기록을 수정하도록 공통 대상으로 변환한다.
function toTarget(item: WatchedItem): RatingTarget {
  return { movieId: item.movie.id, title: item.movie.title, posterUrl: posterSource(item.movie), genreIds: item.movie.genre_ids, rating: item.record.personal_rating };
}

// 보기와 정렬을 주소에 남겨 상세에서 돌아왔을 때 같은 상태로 복원한다.
function replaceQuery(params: { toString(): string }, key: string, value: string, fallback: string) {
  const next = new URLSearchParams(params.toString());
  if (key !== "page") next.delete("page"); // 보기 방식·정렬이 바뀌면 첫 페이지부터
  if (value === fallback) next.delete(key);
  else next.set(key, value);
  const query = next.toString();
  window.history.replaceState(null, "", query ? `?${query}` : window.location.pathname);
}

// WF-17 우측 고정 도장 도구. 들기 모드에서는 커서를 따라다니는 도장을 함께 보여 준다.
function StampTool({ armed, onToggle, follow }: { armed: boolean; onToggle: () => void; follow: boolean }) {
  const cursorRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!armed || !follow) return;
    // 매 움직임마다 다시 렌더링하지 않도록 스타일만 직접 옮긴다.
    function move(event: PointerEvent) {
      const node = cursorRef.current;
      if (!node) return;
      node.style.transform = `translate(${event.clientX + 12}px, ${event.clientY + 12}px)`;
      node.style.opacity = "1";
    }
    window.addEventListener("pointermove", move);
    return () => window.removeEventListener("pointermove", move);
  }, [armed, follow]);

  return (
    <>
      <aside aria-label="도장 도구" data-armed={armed} className={styles.stampTool}>
        <p className={styles.stampToolTitle}>MY RATING</p>
        <div className={`${styles.stampToolMark} transition-transform duration-180 motion-reduce:transition-none ${armed ? "-translate-y-2.5" : ""}`}>
          <RatingStamp value={null} size={120} className="!h-auto !w-full aspect-square" />
        </div>
        <p className={styles.stampToolStatus} aria-live="polite">{armed ? "찍을 티켓을 선택하세요" : ""}</p>
        <button
          type="button"
          aria-pressed={armed}
          onClick={onToggle}
          className={styles.stampToolAction}
        >
          {armed ? "도장 내려놓기" : "도장 집기"}
        </button>
        <p className={styles.stampToolHint}>티켓에 별점을 남겨요</p>
      </aside>
      {armed && follow && (
        <div ref={cursorRef} aria-hidden="true" className="pointer-events-none fixed top-0 left-0 z-40 opacity-0">
          <RatingStamp value={null} size={56} />
        </div>
      )}
    </>
  );
}

// 일반 모드에서는 상세로 이동하고, 도장 들기 모드에서는 같은 자리를 숫자 입력 팝업을 여는 버튼으로 바꾼다.
function TicketCard({ item, armed, pressed, onStamp }: { item: WatchedItem; armed: boolean; pressed: boolean; onStamp: () => void }) {
  if (!armed) {
    return (
      <Link href={`/movies/${item.movie.id}`} aria-label={`${item.movie.title} 상세 보기`} className="block rounded-xl focus-visible:outline-3 focus-visible:outline-offset-4 focus-visible:outline-accent">
        <Ticket item={item} compact pressed={pressed} />
      </Link>
    );
  }
  return (
    <button type="button" onClick={onStamp} aria-label={`${item.movie.title} 티켓에 도장 찍기`} className="group relative block w-full cursor-crosshair rounded-xl text-left focus-visible:outline-none">
      <Ticket item={item} compact pressed={pressed} />
      <span aria-hidden="true" className="pointer-events-none absolute inset-0 hidden rounded-xl bg-accent/5 ring-3 ring-accent ring-inset group-hover:block group-focus-visible:block" />
      <span aria-hidden="true" className="pointer-events-none absolute top-2 left-1/2 hidden -translate-x-1/2 rounded-full bg-accent px-3 py-1 text-xs font-bold text-paper group-hover:block group-focus-visible:block">이 티켓에 찍기</span>
    </button>
  );
}

// 포스터형에서도 제목 이동과 별점 입력의 클릭 영역을 분리한다.
function PosterCard({ item, onRate }: { item: WatchedItem; onRate: () => void }) {
  const rating = item.record.personal_rating;
  // 줄에는 대표 감독 한 명만, 전체 목록은 title로 보여 준다.
  const director = item.directors[0]?.name ?? "정보 없음";
  const allDirectors = item.directors.map((person) => person.name).join(", ") || director;
  return (
    <li className={styles.posterCard}>
      <Link href={`/movies/${item.movie.id}`} className={styles.posterLink}>
        <Poster title={item.movie.title} posterUrl={item.movie.poster_url} posterPath={item.movie.poster_path} genreIds={item.movie.genre_ids} sizes="(max-width: 1023px) 50vw, 243px" className={styles.posterImage} />
        <p title={item.movie.title} className={styles.posterTitle}>{item.movie.title}</p>
        <p title={allDirectors} className={styles.posterMeta}>{[item.movie.release_year, director].filter(Boolean).join(", ")}</p>
      </Link>
      <button
        type="button"
        onClick={onRate}
        aria-label={rating === null ? `${item.movie.title} 별점 등록` : `${item.movie.title} 내 별점 ${formatRating(rating)}점, 수정`}
        className={styles.posterRating}
      >
        <span className="text-accent"><StarShape size={18} fill={rating === null ? 0 : 1} /></span>
        {rating === null ? "별점 등록" : formatRating(rating)}
      </button>
    </li>
  );
}

// 한 페이지 개수: 티켓형은 1·2열(10장 = 2열 5줄), 포스터형은 2·3·4열 어디서나 줄이 꽉 차는 12장.
const PAGE_SIZES: Record<View, number> = { ticket: 10, poster: 12 };

// WF-17 티켓 컬렉션. 티켓형과 포스터형이 같은 목록과 정렬을 공유한다.
export function CollectionView() {
  const params = useSearchParams();
  const view: View = params.get("view") === "poster" ? "poster" : "ticket";
  const sortParam = params.get("sort");
  const sort: WatchedSort = SORTS.some((option) => option.value === sortParam) ? (sortParam as WatchedSort) : "recent";
  const { data, failed, loading, retry } = useWatched(sort);
  const [armed, setArmed] = useState(false);
  const [starTarget, setStarTarget] = useState<RatingTarget | null>(null);
  const [stampTarget, setStampTarget] = useState<RatingTarget | null>(null);
  const [pressedId, setPressedId] = useState<number | null>(null);
  // 저장 성공 직후 재조회가 끝나기 전까지 방금 저장한 별점을 보여 준다. 새 목록이 오면 서버 값을 쓴다.
  const [saved, setSaved] = useState<{ data: WatchedPage | null; movieId: number; value: number | null } | null>(null);
  const sortId = useId();
  const stampArmed = armed && view === "ticket";

  // ESC로 도장 들기를 취소한다. 팝업이 열려 있으면 팝업 닫기가 먼저다.
  useEffect(() => {
    if (!stampArmed || stampTarget) return;
    function onKey(event: KeyboardEvent) {
      if (event.key === "Escape") setArmed(false);
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [stampArmed, stampTarget]);

  const allItems = (data?.items ?? []).map((item) =>
    saved && saved.data === data && saved.movieId === item.movie.id ? { ...item, record: { ...item.record, personal_rating: saved.value } } : item,
  );
  // 전체 목록은 한 번에 받아 두고(정렬은 서버) 화면에서만 나눈다. 범위를 벗어난 page는 마지막 페이지로.
  const pageSize = PAGE_SIZES[view];
  const totalPages = Math.max(1, Math.ceil(allItems.length / pageSize));
  const page = Math.min(totalPages, Math.max(1, Number.parseInt(params.get("page") ?? "1", 10) || 1));
  const items = allItems.slice((page - 1) * pageSize, page * pageSize);
  function goToPage(next: number) {
    replaceQuery(params, "page", String(next), "1");
    window.scrollTo({ top: 0, behavior: "smooth" });
  }

  return (
    <div className={styles.collection}>
      <header className={styles.collectionHeader}>
        <Link href="/mypage/archive" aria-label="뒤로가기" className={styles.backLink}>‹ 나의 아카이브</Link>
        <h1>티켓 컬렉션</h1>
        <p className={styles.collectionSubtitle}>{data ? `내가 감상한 작품 ${data.collection_total}편` : loading ? "관람 기록을 불러오는 중" : "관람 기록을 확인해 주세요"}</p>
        <div className={styles.toolbar}>
          <div role="group" aria-label="보기 방식" className={styles.segments}>
            {(["ticket", "poster"] as const).map((option) => (
              <button
                key={option}
                type="button"
                aria-pressed={view === option}
                onClick={() => replaceQuery(params, "view", option, "ticket")}
              >
                {option === "ticket" ? "티켓형" : "포스터형"}
              </button>
            ))}
          </div>
          <div className={styles.sort}>
            <label htmlFor={sortId} className="sr-only">정렬</label>
            {/* 선택 상자는 유지하고 보이는 화살표만 현재 정렬 문구 바로 뒤에 둔다. */}
              <select id={sortId} value={sort} onChange={(event) => replaceQuery(params, "sort", event.target.value, "recent")}>
                {SORTS.map((option) => <option key={option.value} value={option.value}>{option.label}</option>)}
              </select>
              <span aria-hidden="true" className={styles.sortText}>{SORTS.find((option) => option.value === sort)?.label}<span className={styles.sortArrow} /></span>
          </div>
        </div>
      </header>

      {loading ? (
        <div role="status" aria-label="티켓 컬렉션 불러오는 중" className={`${styles.loading} ${view === "ticket" ? styles.ticketGrid : styles.posterGrid}`}>
          {Array.from({ length: 4 }, (_, index) => <Skeleton key={index} className={view === "ticket" ? "aspect-[513/303.75] w-full motion-reduce:animate-none" : "aspect-[242.578/339.609] w-full motion-reduce:animate-none"} />)}
        </div>
      ) : failed ? (
        <div className={styles.collectionState}><ErrorState message="티켓 컬렉션을 불러오지 못했어요." onRetry={retry} /></div>
      ) : items.length === 0 ? (
        <div className={styles.collectionState}><EmptyState message="아직 모은 티켓이 없어요." action={<Link href="/search" className="text-accent underline underline-offset-4">영화 탐색하기</Link>} /></div>
      ) : view === "ticket" ? (
        <div className={styles.ticketArea}>
          <ul className={styles.ticketGrid}>
            {items.map((item) => (
              <li key={item.movie.id}>
                <TicketCard item={item} armed={stampArmed} pressed={pressedId === item.movie.id} onStamp={() => setStampTarget(toTarget(item))} />
              </li>
            ))}
          </ul>
          <StampTool armed={stampArmed} follow={!stampTarget} onToggle={() => setArmed((value) => !value)} />
        </div>
      ) : (
        <ul className={styles.posterGrid}>
          {items.map((item) => <PosterCard key={item.movie.id} item={item} onRate={() => setStarTarget(toTarget(item))} />)}
        </ul>
      )}
      {!loading && !failed && totalPages > 1 && (
        <div className={styles.collectionPages}>
          <Pagination page={page} totalPages={totalPages} hasNext={page < totalPages} onPage={goToPage} />
        </div>
      )}

      <StarRatingModal target={starTarget} onClose={() => setStarTarget(null)} onSaved={(movieId, value) => setSaved({ data, movieId, value })} />
      <StampRatingModal
        target={stampTarget}
        onClose={() => setStampTarget(null)}
        onSaved={(movieId, value) => {
          // 저장 성공 뒤에만 압착 애니메이션을 표시하고 도장 들기를 끝낸다.
          setSaved({ data, movieId, value });
          setPressedId(movieId);
          setArmed(false);
        }}
      />
    </div>
  );
}
