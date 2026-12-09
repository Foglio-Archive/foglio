import { ApiError } from "@/lib/api/errors";
import { BRIEFS, type MockState } from "@/lib/api/mock/home";
import { DIRECTORS, findMovie } from "@/lib/api/mock/movie";
import type { MovieRecord, WatchedItem, WatchedPage, WatchedSort } from "@/lib/types/archive";

// mock: API 명세 5장(/api/me/watched, /api/me/watchlist)이 나오기 전까지 쓰는 브라우저 저장소 기반 가짜 응답이다.
// 상세, 아카이브, 티켓 컬렉션이 모두 이 한 저장소를 읽어 같은 영화에 같은 별점을 보여 준다.
// 새로고침 후에도 유지되도록 localStorage에 저장한다. 실제 API가 연결되면 이 파일을 지운다.

const STORAGE_KEY = "foglio.mock.archive.v1";
const LATENCY_MS = 400;
const wait = () => new Promise((resolve) => setTimeout(resolve, LATENCY_MS));

type Stored = {
  ticket_id: string;
  ticket_number: string;
  watched_date: string;
  personal_rating: number | null;
  // 같은 날 관람한 작품끼리 최근순을 정하는 등록 순서.
  seq: number;
};

type State = { lastTicket: number; watched: Record<number, Stored>; bookmarked: number[] };

// TMDB 장르 영어 이름. 실제로는 API의 primary_genre_name_en을 쓴다.
const GENRE_EN: Record<number, string> = {
  28: "Action", 12: "Adventure", 16: "Animation", 35: "Comedy", 80: "Crime", 99: "Documentary", 18: "Drama",
  10751: "Family", 14: "Fantasy", 36: "History", 27: "Horror", 10402: "Music", 9648: "Mystery", 10749: "Romance",
  878: "Science Fiction", 10770: "TV Movie", 53: "Thriller", 10752: "War", 37: "Western",
};

// 처음 방문했을 때 빈 화면만 보이지 않도록 예시 관람 기록 4편을 넣는다.
function seed(): State {
  const rows: [number, string, number | null][] = [
    [157336, "2026-11-02", 4.5],
    [666277, "2026-11-20", null],
    [693134, "2026-12-01", 4],
    [329865, "2026-12-05", null],
  ];
  const watched: Record<number, Stored> = {};
  rows.forEach(([id, date, rating], index) => {
    watched[id] = { ticket_id: `seed-${index + 1}`, ticket_number: String(index + 1).padStart(6, "0"), watched_date: date, personal_rating: rating, seq: index + 1 };
  });
  return { lastTicket: rows.length, watched, bookmarked: [] };
}

let state: State | null = null;
let version = 0;
const listeners = new Set<() => void>();

// 브라우저에서 처음 접근할 때만 저장소를 읽는다. 서버 렌더링 중에는 예시 값만 쓴다.
function current(): State {
  if (state) return state;
  if (typeof window === "undefined") return seed();
  try {
    const raw = window.localStorage.getItem(STORAGE_KEY);
    state = raw ? (JSON.parse(raw) as State) : seed();
  } catch {
    state = seed();
  }
  return state;
}

// 변경을 저장하고 구독 중인 화면에 다시 조회하라고 알린다(명세의 캐시 무효화 역할).
function commit(next: State) {
  state = next;
  version += 1;
  try {
    window.localStorage.setItem(STORAGE_KEY, JSON.stringify(next));
  } catch {
    // 저장 공간을 못 쓰면 메모리 값만 유지한다.
  }
  listeners.forEach((listener) => listener());
}

export function subscribeArchive(listener: () => void) {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

export function getArchiveVersion() {
  return version;
}

function toRecord(movieId: number, s: State): MovieRecord {
  const row = s.watched[movieId];
  return {
    movie_id: movieId,
    watched: Boolean(row),
    bookmarked: s.bookmarked.includes(movieId),
    ticket_id: row?.ticket_id ?? null,
    ticket_number: row?.ticket_number ?? null,
    watched_date: row?.watched_date ?? null,
    personal_rating: row?.personal_rating ?? null,
  };
}

// 상세 응답의 내 기록 필드 대신 쓰는 동기 조회. 실제로는 GET /api/movies/{id} 응답에 들어 있다.
export function getMovieRecord(movieId: number): MovieRecord {
  return toRecord(movieId, current());
}

function kstToday(): string {
  return new Date(Date.now() + 9 * 3600_000).toISOString().slice(0, 10);
}

function toItem(movieId: number, s: State): WatchedItem {
  const movie = findMovie(movieId);
  const record = toRecord(movieId, s);
  const primary = movie.genre_ids[0] ?? null;
  return {
    movie: { ...movie, watched: true, bookmarked: record.bookmarked, personal_rating: record.personal_rating },
    record,
    runtime_minutes: BRIEFS[movieId]?.runtime_minutes ?? null,
    directors: DIRECTORS[movieId] ? [DIRECTORS[movieId]] : [],
    primary_genre_id: primary,
    primary_genre_name_en: primary === null ? null : (GENRE_EN[primary] ?? null),
  };
}

// 평점 정렬은 값이 없는 작품을 마지막에 두고, 동률은 최근 관람 후 영화 ID 순으로 정한다.
function compare(sort: WatchedSort, s: State) {
  const recent = (a: number, b: number) => s.watched[b].seq - s.watched[a].seq || a - b;
  const byScore = (score: (id: number) => number | null) => (a: number, b: number) => {
    const x = score(a);
    const y = score(b);
    if (x === null && y === null) return recent(a, b);
    if (x === null) return 1;
    if (y === null) return -1;
    return y - x || recent(a, b);
  };
  switch (sort) {
    case "oldest":
      return (a: number, b: number) => s.watched[a].seq - s.watched[b].seq || a - b;
    case "personal_rating":
      return byScore((id) => s.watched[id].personal_rating);
    case "tmdb_rating":
      return byScore((id) => findMovie(id).rating);
    default:
      return recent;
  }
}

type ListOptions = { sort?: WatchedSort; page?: number; pageSize?: number; mockState?: MockState };

// GET /api/me/watched. 아카이브는 recent 고정, 컬렉션은 정렬 옵션을 넘긴다.
export async function getWatched(options: ListOptions = {}): Promise<WatchedPage> {
  const { sort = "recent", page = 1, pageSize = 100, mockState } = options;
  if (mockState === "loading") return new Promise(() => {});
  await wait();
  if (mockState === "error") throw new ApiError(503, "UPSTREAM_UNAVAILABLE");
  const s = current();
  const ids = mockState === "empty" ? [] : Object.keys(s.watched).map(Number).sort(compare(sort, s));
  const items = ids.slice((page - 1) * pageSize, page * pageSize).map((id) => toItem(id, s));
  const totalPages = Math.max(1, Math.ceil(ids.length / pageSize));
  return { items, page, page_size: pageSize, total: ids.length, total_pages: totalPages, has_next: page < totalPages, collection_total: ids.length };
}

// PUT /api/me/watched/{id}. 관람 기록과 티켓 생성, 관심 제거를 한 번에 처리하고 재호출이면 기존 기록을 유지한다.
export async function putWatched(movieId: number): Promise<MovieRecord> {
  findMovie(movieId);
  await wait();
  const s = current();
  if (s.watched[movieId]) return toRecord(movieId, s);
  const next = s.lastTicket + 1;
  const seq = Math.max(0, ...Object.values(s.watched).map((row) => row.seq)) + 1;
  const row: Stored = { ticket_id: `mock-${next}`, ticket_number: String(next).padStart(6, "0"), watched_date: kstToday(), personal_rating: null, seq };
  commit({ lastTicket: next, watched: { ...s.watched, [movieId]: row }, bookmarked: s.bookmarked.filter((id) => id !== movieId) });
  return toRecord(movieId, current());
}

// DELETE /api/me/watched/{id}. 기록과 별점을 함께 지우고, 관심 상태는 복구하지 않는다.
export async function deleteWatched(movieId: number): Promise<void> {
  await wait();
  const s = current();
  if (!s.watched[movieId]) return;
  const watched = { ...s.watched };
  delete watched[movieId];
  commit({ ...s, watched });
}

type WriteOptions = { mockError?: boolean };

// 0.5~5.0, 0.5 단위만 유효하다. 0은 미평가가 아니므로 범위 밖 값으로 거절한다.
export function isValidRating(value: number) {
  return Number.isFinite(value) && value >= 0.5 && value <= 5 && Number.isInteger(value * 2);
}

// PUT /api/me/watched/{id}/rating. 미관람이면 409 WATCH_REQUIRED.
export async function putRating(movieId: number, rating: number, options: WriteOptions = {}): Promise<MovieRecord> {
  await wait();
  if (options.mockError) throw new ApiError(503, "UPSTREAM_UNAVAILABLE");
  if (!isValidRating(rating)) throw new ApiError(422, "INVALID_RATING");
  const s = current();
  const row = s.watched[movieId];
  if (!row) throw new ApiError(409, "WATCH_REQUIRED");
  commit({ ...s, watched: { ...s.watched, [movieId]: { ...row, personal_rating: rating } } });
  return toRecord(movieId, current());
}

// DELETE /api/me/watched/{id}/rating. 기록이나 별점이 이미 없어도 성공으로 본다.
export async function deleteRating(movieId: number, options: WriteOptions = {}): Promise<void> {
  await wait();
  if (options.mockError) throw new ApiError(503, "UPSTREAM_UNAVAILABLE");
  const s = current();
  const row = s.watched[movieId];
  if (!row || row.personal_rating === null) return;
  commit({ ...s, watched: { ...s.watched, [movieId]: { ...row, personal_rating: null } } });
}

// 모달의 저장 버튼 하나로 등록, 수정(PUT)과 지우기(DELETE)를 나눠 부른다.
export async function saveRating(movieId: number, rating: number | null, options: WriteOptions = {}): Promise<void> {
  if (rating === null) await deleteRating(movieId, options);
  else await putRating(movieId, rating, options);
}

// PUT /api/me/watchlist/{id}. 이미 본 영화는 409 ALREADY_WATCHED.
export async function putWatchlist(movieId: number): Promise<MovieRecord> {
  await wait();
  const s = current();
  if (s.watched[movieId]) throw new ApiError(409, "ALREADY_WATCHED");
  if (!s.bookmarked.includes(movieId)) commit({ ...s, bookmarked: [...s.bookmarked, movieId] });
  return toRecord(movieId, current());
}

export async function deleteWatchlist(movieId: number): Promise<void> {
  await wait();
  const s = current();
  if (s.bookmarked.includes(movieId)) commit({ ...s, bookmarked: s.bookmarked.filter((id) => id !== movieId) });
}
