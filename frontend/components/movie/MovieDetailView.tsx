"use client";

import Image from "next/image";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useRef, useState } from "react";

import { useRecordsVersion } from "@/components/archive/useWatched";
import { Poster } from "@/components/movie/Poster";
import { StarRatingModal } from "@/components/rating/StarRatingModal";
import { formatRating, StarShape } from "@/components/rating/Stars";
import { posterSource, type RatingTarget } from "@/components/rating/useRatingDraft";
import { Button } from "@/components/ui/Button";
import { Modal } from "@/components/ui/Modal";
import { EmptyState, ErrorState, Skeleton } from "@/components/ui/States";
import { useToast } from "@/components/ui/Toast";
import { ApiError } from "@/lib/api/errors";
import { deleteWatched, deleteWatchlist, findWatchedRecord, putWatched, putWatchlist, recordErrorMessage, refreshOnConflict } from "@/lib/api/records";
import { getMovieDetail, getSimilar } from "@/lib/api/movies";
import type { MovieRecord } from "@/lib/types/archive";
import type { MovieDetail, MovieSummary, PersonSummary } from "@/lib/types/movie";

import styles from "./MovieDetailView.module.css";
import { ottLogoSrc } from "@/lib/design/providers";

type Result = { key: string; data: MovieDetail | null; missing: boolean; failed: boolean };

// 포스터와 정보 패널 자리를 유지해 로딩 중 화면 이동을 줄인다.
export function MovieDetailSkeleton() {
  return (
    <div role="status" aria-label="영화 상세 불러오는 중" className={styles.page}>
      <span className="sr-only">영화 정보를 불러오는 중...</span>
      <div className="grid gap-8 md:grid-cols-[280px_minmax(0,1fr)]">
        <Skeleton className="aspect-[2/3] w-full" />
        <div className="flex flex-col gap-6">
          <Skeleton className="h-12 w-3/4" />
          <Skeleton className="h-6 w-1/2" />
          <Skeleton className="h-36 w-full" />
          <Skeleton className="h-11 w-2/3" />
        </div>
      </div>
    </div>
  );
}

// 이름 링크는 유지하고 티켓의 한 줄 크레딧으로 배치한다.
function PeopleList({ title, people }: { title: string; people: PersonSummary[] }) {
  return (
    <p className={styles.people}>
      <span>{title}</span>
      <span>{people.length ? people.slice(0, 10).map((person, index) => (
        <span key={person.id}>{index > 0 && ", "}<Link href={`/people/${person.id}`}>{person.name}</Link></span>
      )) : "등록된 인물 정보가 없어요."}</span>
    </p>
  );
}

// TMDB KR 등급 코드를 관람 등급 문구로 바꾼다. 모르는 값은 그대로 둔다.
const CERTIFICATIONS: Record<string, string> = { ALL: "전체 관람가", "12": "12세 관람가", "15": "15세 관람가", "18": "청소년 관람불가", "19": "청소년 관람불가" };
function certificationLabel(value: string | null | undefined) {
  return value ? CERTIFICATIONS[value.trim().toUpperCase()] ?? value : null;
}

// 이전·다음 카드는 가로 목록 안에서만 이동해 페이지 폭을 늘리지 않는다. 양 끝에서는 그 방향 버튼을 끈다.
function SimilarMovies({ movies }: { movies: MovieSummary[] }) {
  const row = useRef<HTMLUListElement>(null);
  const [edge, setEdge] = useState({ start: true, end: false });
  const measure = useCallback(() => {
    const element = row.current;
    if (!element) return;
    setEdge({ start: element.scrollLeft <= 2, end: element.scrollLeft + element.clientWidth >= element.scrollWidth - 2 });
  }, []);
  useEffect(() => {
    measure();
    window.addEventListener("resize", measure);
    return () => window.removeEventListener("resize", measure);
  }, [measure, movies]);
  function move(direction: 1 | -1) {
    const element = row.current;
    if (!element) return;
    element.scrollBy({ left: direction * element.clientWidth, behavior: window.matchMedia("(prefers-reduced-motion: reduce)").matches ? "instant" : "smooth" });
  }
  const arrow = (d: string) => <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.5" aria-hidden="true"><path d={d} /></svg>;
  return (
    <section aria-labelledby="similar-title" className={styles.similar}>
      <h2 id="similar-title">비슷한 영화</h2>
      <div className={styles.similarContent}>
        <button type="button" aria-label="이전 비슷한 영화" className={styles.next} disabled={edge.start} onClick={() => move(-1)}>{arrow("M20 12H4m7-7-7 7 7 7")}</button>
        <ul ref={row} className={styles.similarRow} onScroll={measure}>
          {movies.map((movie) => (
            <li key={movie.id}>
              <Link href={`/movies/${movie.id}`} className={styles.similarCard}>
                <Poster title={movie.title} posterUrl={movie.backdrop_url ?? movie.poster_url} posterPath={movie.backdrop_url ? null : movie.poster_path} genreIds={movie.genre_ids} sizes="190px" className={styles.similarPoster} />
                <span className={styles.similarCaption}>{movie.title}</span>
              </Link>
            </li>
          ))}
        </ul>
        <button type="button" aria-label="다음 비슷한 영화" className={styles.next} disabled={edge.end} onClick={() => move(1)}>{arrow("M4 12h16m-7-7 7 7-7 7")}</button>
      </div>
    </section>
  );
}

// 유사 작품 장애를 상세 본문과 분리해 부분 결과와 재시도를 유지한다.
function SimilarSection({ id }: { id: number }) {
  const [attempt, setAttempt] = useState(0);
  const [result, setResult] = useState<{ key: string; data?: Awaited<ReturnType<typeof getSimilar>>; failed?: boolean } | null>(null);
  const key = `${id}:${attempt}`;
  useEffect(() => {
    let active = true;
    getSimilar(id).then((data) => active && setResult({ key, data }), () => active && setResult({ key, failed: true }));
    return () => { active = false; };
    // 재시도와 영화 ID가 요청을 구분한다.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key]);
  const current = result?.key === key ? result : null;
  if (!current) return <p role="status">비슷한 영화 불러오는 중...</p>;
  if (current.failed) return <ErrorState message="비슷한 영화를 불러오지 못했어요." onRetry={() => setAttempt((value) => value + 1)} />;
  return <>{current.data?.items.length ? <SimilarMovies movies={current.data.items} /> : <EmptyState message="비슷한 영화가 없어요." />}</>;
}

// 홈과 같은 OTT 로고 원본을 써서 어느 화면에서나 같은 로고가 보이게 한다.
const PROVIDER_LOGOS: Record<string, string> = Object.fromEntries(
  ["netflix", "disney_plus", "wavve", "apple_tv", "watcha", "tving", "coupang_play"].map((code) => [code, ottLogoSrc(code)]),
);

// 영화가 바뀌면 지역 상태도 새로 만들어 다른 작품의 선택을 남기지 않는다.
function DetailContent({ movie, mockTrailer }: { movie: MovieDetail; mockTrailer: boolean }) {
  const router = useRouter();
  const show = useToast();
  // 변경 성공 응답(MovieRecord)은 상세를 다시 받기 전까지 이 상세 응답에만 덮어 쓴다. 새 상세가 오면 서버 값을 쓴다.
  const [own, setOwn] = useState<{ base: MovieDetail; record: MovieRecord } | null>(null);
  // 상세 응답에는 티켓 번호와 관람일이 없어 PUT 응답이나 관람 목록에서 받은 기록을 따로 둔다.
  const [ticket, setTicket] = useState<MovieRecord | null>(null);
  const fromDetail: MovieRecord = {
    movie_id: movie.id,
    watched: movie.watched,
    bookmarked: movie.bookmarked,
    ticket_id: movie.watched ? (ticket?.ticket_id ?? null) : null,
    ticket_number: movie.watched ? (ticket?.ticket_number ?? null) : null,
    watched_date: movie.watched ? (ticket?.watched_date ?? null) : null,
    personal_rating: movie.personal_rating,
  };
  const record = own?.base === movie ? own.record : fromDetail;
  const { bookmarked, watched } = record;
  const rating = record.personal_rating;
  const [pending, setPending] = useState<"watch" | "bookmark" | null>(null);
  const [unwatchOpen, setUnwatchOpen] = useState(false);
  const [ratingTarget, setRatingTarget] = useState<RatingTarget | null>(null);
  const [allProviders, setAllProviders] = useState(false);
  const [trailerOpen, setTrailerOpen] = useState(false);
  const providers = allProviders ? movie.providers : movie.providers.slice(0, 3);
  const hasTrailer = mockTrailer || (movie.trailer_status === "available" && movie.trailer !== null);
  const trailerMessage = movie.trailer_status === "unavailable" ? "예고편 정보를 확인할 수 없어요." : "예고편 없음";
  const needsTicket = movie.watched && ticket === null;

  // 새로고침 등으로 이미 본 영화에 들어오면 관람 목록에서 티켓 번호와 관람일을 찾는다.
  useEffect(() => {
    if (!needsTicket) return;
    const controller = new AbortController();
    findWatchedRecord(movie.id, controller.signal).then((found) => found && setTicket(found), () => undefined);
    return () => controller.abort();
  }, [movie.id, needsTicket]);

  const runtime = movie.runtime_minutes ? `${Math.floor(movie.runtime_minutes / 60)}시간 ${movie.runtime_minutes % 60}분` : null;

  // 요청 중에는 같은 버튼을 다시 누를 수 없게 하고, 실패하면 화면 값을 그대로 둔다. 409는 이유를 알리고 최신 값을 다시 받는다.
  async function run(kind: "watch" | "bookmark", task: () => Promise<unknown>, done: string, fail: string) {
    setPending(kind);
    try {
      await task();
      show(done);
      return true;
    } catch (error) {
      show(recordErrorMessage(error, fail), "error");
      refreshOnConflict(error);
      return false;
    } finally {
      setPending(null);
    }
  }

  // 티켓 번호와 관람일(KST)은 서버가 발급한 값을 그대로 쓴다. 관심 해제도 서버 응답을 따른다.
  async function markWatched() {
    await run("watch", async () => {
      const saved = await putWatched(movie.id);
      setOwn({ base: movie, record: saved });
      setTicket(saved);
    }, "봤어요에 기록했어요. 아카이브에 티켓이 생겼어요.", "관람 기록을 저장하지 못했어요. 다시 시도해 주세요.");
  }

  // 삭제 실패 시 확인창을 유지해 재시도할 수 있게 한다.
  async function unwatch() {
    const ok = await run("watch", async () => {
      await deleteWatched(movie.id);
      setOwn({ base: movie, record: { ...record, watched: false, bookmarked: false, ticket_id: null, ticket_number: null, watched_date: null, personal_rating: null } });
      setTicket(null);
    }, "관람 기록을 지웠어요.", "관람 기록을 지우지 못했어요. 다시 시도해 주세요.");
    if (ok) setUnwatchOpen(false);
  }

  return (
    <>
      <button type="button" aria-label="뒤로가기" className={styles.back} onClick={() => {
        // 직접 진입한 탭에서는 탐색 화면을 복귀 지점으로 쓴다.
        if (window.history.length > 1) window.history.back();
        else router.push("/search");
      }}><Image src="/movie-detail/back.svg" width={37} height={37} alt="" /></button>
      <article className={styles.ticket} aria-label={`${movie.title} 영화 티켓`}>
        <div className={styles.stub} data-measure="poster">
          <Poster title={movie.title} posterUrl={movie.poster_url} posterPath={movie.poster_path} genreIds={movie.genre_ids} sizes="(max-width: 1023px) 260px, 402px" className={styles.poster} />
        </div>
        <div className={styles.body} data-measure="ticket-body">
          <div className={styles.bodyScroll}>
          <div className={styles.ticketNumber}><span>FOGLIO MOVIE TICKET</span><span>NO. {String(movie.id).padStart(6, "0")}</span></div>
          <header className={styles.heading}>
            <div className={styles.titles}>
              <h1 data-measure="title">{movie.title}</h1>
              <p className={styles.original}>{movie.original_title} / {movie.release_year ?? "개봉 연도 미정"}</p>
            </div>
            <div className={styles.rating} data-measure="rating">
              <strong><svg width="36" height="36" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="m12 1 3.1 7.2 7.9.7-6 5.2 1.8 7.8-6.8-4.1-6.8 4.1L7 14.1 1 8.9l7.9-.7Z" /></svg>{movie.rating?.toFixed(1) ?? "-"}</strong>
              <span>({movie.vote_count.toLocaleString("en-US")})</span>
            </div>
            <button
              type="button"
              aria-pressed={bookmarked}
              aria-label={watched ? "이미 본 영화는 보고 싶은 목록에 담을 수 없어요" : bookmarked ? "보고 싶은 목록에서 빼기" : "보고 싶은 목록에 담기"}
              title={watched ? "이미 본 영화예요" : undefined}
              disabled={watched || pending !== null}
              className={`${styles.bookmark} disabled:cursor-not-allowed disabled:opacity-40`}
              onClick={() => run("bookmark", async () => {
                if (bookmarked) {
                  await deleteWatchlist(movie.id);
                  setOwn({ base: movie, record: { ...record, bookmarked: false } });
                } else {
                  setOwn({ base: movie, record: await putWatchlist(movie.id) });
                }
              }, bookmarked ? "보고 싶은 목록에서 뺐어요." : "보고 싶은 목록에 담았어요.", "보고 싶은 목록을 바꾸지 못했어요.")}
            >
              <svg width="36" height="49" viewBox="0 0 36 49" fill={bookmarked ? "currentColor" : "none"} stroke="currentColor" strokeWidth="2" aria-hidden="true"><path d="M1 47V5a4 4 0 0 1 4-4h26a4 4 0 0 1 4 4v42L18 36Z" /></svg>
            </button>
          </header>
          <div className={styles.genre}><span data-measure="genre">{[movie.genres.map((genre) => genre.name).join(", "), runtime, certificationLabel(movie.certification)].filter(Boolean).join("   |   ")}</span></div>
          <section className={styles.story} aria-label="줄거리와 제작진">
            <div className={styles.synopsis}>
              <p data-measure="overview">{movie.overview || "줄거리 정보가 없어요."}</p>
              <div className={styles.credits}><PeopleList title="감독" people={movie.directors} /><PeopleList title="출연" people={movie.cast} /></div>
              {movie.kr_release_date && <p className={styles.release}>국내 개봉 {movie.kr_release_date}</p>}
              {movie.release_status === "unavailable" && <p className={styles.release}>국내 개봉 정보를 확인할 수 없어요.</p>}
            </div>
            <div className={styles.trailerSlot}>
              <button type="button" className={styles.trailer} data-measure="trailer" aria-label={hasTrailer ? "예고편 재생" : trailerMessage} disabled={!hasTrailer} onClick={() => setTrailerOpen(true)}>
                {/* 예고편 키가 있으면 YouTube 썸네일을, 없으면 제목 자리표시를 보여 준다. */}
                {movie.trailer ? <Image src={`https://i.ytimg.com/vi/${movie.trailer.key}/maxresdefault.jpg`} alt="" fill sizes="283px" loading="eager" /> : <span className={styles.trailerPlaceholder}>{movie.title}</span>}
                {hasTrailer && <svg width="30" height="36" viewBox="0 0 30 36" fill="currentColor" aria-hidden="true"><path d="M3 2v32l25-16Z" /></svg>}
                {!hasTrailer && <span className={styles.trailerUnavailable}>{trailerMessage}</span>}
              </button>
            </div>
          </section>
          <div className={styles.actions}>
            <section className={styles.providers} aria-labelledby="providers-title">
              <h2 id="providers-title">시청 가능한 OTT</h2>
              {movie.providers_status === "available" && providers.length > 0 ? (
                <div className={styles.providerContent}>
                  <ul id={`movie-${movie.id}-providers`} className={styles.providerList}>
                    {providers.map((provider) => {
                      const logo = provider.logo_url ?? (provider.code ? PROVIDER_LOGOS[provider.code] : null);
                      return <li key={provider.provider_id} className={`${styles.chip} ${provider.subscribed ? styles.chipSubscribed : ""}`}>{logo && <Image src={logo} width={34} height={22} alt="" />}<span>{provider.name}{provider.subscribed && <span className="sr-only"> (내 구독)</span>}<small> {provider.types.map((type) => ({ flatrate: "구독", rent: "대여", buy: "구매", free: "무료", ads: "광고 포함" })[type] ?? type).join(", ")}</small></span></li>;
                    })}
                  </ul>
                  {movie.providers.length > 3 && <button type="button" className={styles.more} aria-label={allProviders ? "OTT 접기" : `OTT 더보기 (+${movie.providers.length - 3})`} aria-expanded={allProviders} aria-controls={`movie-${movie.id}-providers`} onClick={() => setAllProviders((value) => !value)}>{allProviders ? "-" : "+"}</button>}
                </div>
              ) : <p className={styles.metadataMessage}>{movie.providers_status === "unavailable" ? "시청 가능한 OTT 정보를 확인할 수 없어요." : "국내 시청 가능한 OTT 정보가 없어요."}</p>}
            </section>
            <section className={`${styles.records} relative`} aria-labelledby="records-title">
              <h2 id="records-title">내 기록</h2>
              <div className={styles.recordButtons} data-measure="records">
                <button
                  type="button"
                  className={`${styles.record} ${styles.watched} disabled:cursor-not-allowed`}
                  aria-pressed={watched}
                  disabled={pending !== null}
                  onClick={() => (watched ? setUnwatchOpen(true) : markWatched())}
                >
                  <svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="3" aria-hidden="true"><path d="m4 12 5 5L20 6" /></svg>
                  {pending === "watch" ? "저장 중..." : "봤어요"}
                </button>
                <button
                  type="button"
                  className={`${styles.record} disabled:cursor-not-allowed ${rating !== null ? "text-accent" : ""}`}
                  disabled={!watched || pending !== null}
                  aria-describedby={watched ? undefined : "rating-hint"}
                  onClick={() => setRatingTarget({ movieId: movie.id, title: movie.title, posterUrl: posterSource(movie), genreIds: movie.genre_ids, rating })}
                >
                  <StarShape size={18} fill={rating === null ? 0 : 1} />
                  {rating === null ? "나의 별점" : `${formatRating(rating)} / 5.0`}
                </button>
              </div>
              {/* 안내와 관람 정보는 여백에 배치해 비슷한 영화의 위치를 유지한다. */}
              {watched && record.watched_date && <p className={styles.recordNote} title={`${record.watched_date.replaceAll("-", ".")} 관람, 티켓 No.${record.ticket_number}`}>{record.watched_date.replaceAll("-", ".")} 관람, 티켓 No.{record.ticket_number}</p>}
              {!watched && <p id="rating-hint" className={styles.recordNote}>봤어요를 누르면 별점을 남길 수 있어요.</p>}
            </section>
          </div>
          <SimilarSection id={movie.id} />
          </div>
        </div>
      </article>
      <Modal open={trailerOpen} wide title={`${movie.title} 예고편`} onClose={() => setTrailerOpen(false)}>
        {/* 닫힌 뒤 콘텐츠를 제거해 재생 상태가 남지 않게 한다. */}
        {trailerOpen && (movie.trailer ? (
          <iframe className="aspect-video w-full rounded-lg" src={`https://www.youtube-nocookie.com/embed/${movie.trailer.key}?autoplay=1`} title={`${movie.title} 예고편`} allow="autoplay; encrypted-media; picture-in-picture" allowFullScreen />
        ) : <div className="flex aspect-video items-center justify-center rounded-lg bg-line/60 p-6 text-center">API에서 영상 키를 제공하면 이곳에 플레이어가 표시돼요.</div>)}
      </Modal>
      <Modal
        open={unwatchOpen}
        busy={pending === "watch"}
        title="관람 기록을 지울까요?"
        onClose={() => setUnwatchOpen(false)}
        actions={
          <>
            <Button variant="secondary" disabled={pending === "watch"} onClick={() => setUnwatchOpen(false)}>취소</Button>
            <Button disabled={pending === "watch"} onClick={unwatch}>{pending === "watch" ? "지우는 중..." : "기록 지우기"}</Button>
          </>
        }
      >
        아카이브 티켓과 내 별점이 함께 지워져요. 보고 싶은 목록은 다시 채워지지 않아요.
      </Modal>
      <StarRatingModal target={ratingTarget} onClose={() => setRatingTarget(null)} onSaved={(_, value) => setOwn({ base: movie, record: { ...record, personal_rating: value } })} />
    </>
  );
}

// 요청 조건과 응답을 묶어 빠른 이동과 재시도 중 늦게 도착한 응답을 버린다.
export function MovieDetailView({ id }: { id: number }) {
  const [attempt, setAttempt] = useState(0);
  const [result, setResult] = useState<Result | null>(null);
  const key = JSON.stringify([id, attempt]);
  const version = useRecordsVersion();
  const seenVersion = useRef(version);

  // 관람, 관심, 별점이 바뀌면 화면을 비우지 않고 상세를 다시 받아 서버 값으로 맞춘다. 실패하면 지금 값을 둔다.
  useEffect(() => {
    if (version === seenVersion.current) return;
    seenVersion.current = version;
    const controller = new AbortController();
    getMovieDetail(id, controller.signal).then(
      (data) => setResult((previous) => (previous?.key === key && previous.data ? { ...previous, data } : previous)),
      () => undefined,
    );
    return () => controller.abort();
    // 버전이 바뀔 때만 조용히 다시 받는다.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [version]);

  useEffect(() => {
    let active = true;
    getMovieDetail(id).then(
      (data) => active && setResult({ key, data, missing: false, failed: false }),
      (error: unknown) => active && setResult({ key, data: null, missing: error instanceof ApiError && error.status === 404, failed: true }),
    );
    return () => {
      active = false;
    };
    // key가 id, attempt를 모두 담는다.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key]);

  const current = result?.key === key ? result : null;
  if (!current) return <MovieDetailSkeleton />;
  return (
    <div className={styles.page}>
      {current.missing ? <EmptyState message="영화를 찾을 수 없어요." action={<Link href="/search" className="text-accent underline">영화 탐색으로</Link>} /> : current.failed ? <ErrorState message="영화 정보를 불러오지 못했어요." onRetry={() => setAttempt((value) => value + 1)} /> : current.data && <DetailContent key={current.data.id} movie={current.data} mockTrailer={false} />}
    </div>
  );
}
