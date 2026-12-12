import { apiRequest } from "./client";
import { isApiError } from "./errors";
import type { MovieRecord, WatchedItem, WatchedPage, WatchedSort, WatchlistPage, WatchlistQuery } from "@/lib/types/archive";

// 팀 노션 03 API 설계 5장 /api/me/watched, /api/me/watchlist 클라이언트.
// PUT은 200 MovieRecord를 돌려주고 DELETE는 204라 본문을 읽지 않는다(apiRequest가 204를 처리).

// 서버 한 페이지 최대 크기. 아카이브와 컬렉션은 전체 목록을 쓰므로 이 크기로 끝까지 이어 받는다.
const MAX_PAGE_SIZE = 50;

let version = 0;
const listeners = new Set<() => void>();

// 기록이 바뀐 화면을 다시 조회하게 하는 구독. 상세, 홈, 보고 싶은 목록, 아카이브, 컬렉션이 같은 버전을 본다.
export function subscribeRecords(listener: () => void) {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

export function getRecordsVersion() {
  return version;
}

// 서버가 변경을 성공으로 응답한 뒤에만 부른다. 실패하면 버전을 올리지 않아 화면 값이 그대로 남는다.
export function invalidateRecords() {
  version += 1;
  listeners.forEach((listener) => listener());
}

// 변경 요청이 성공하면 관련 화면을 다시 조회하도록 알린다.
async function mutate<T>(request: Promise<T>): Promise<T> {
  const result = await request;
  invalidateRecords();
  return result;
}

// GET /api/me/watched. 아카이브(recent)와 컬렉션(정렬 선택)이 같은 API와 collection_total을 쓴다.
// year, q 필터는 서버 P1 범위라 보내지 않는다.
export async function getWatched(sort: WatchedSort, signal?: AbortSignal): Promise<WatchedPage> {
  const items: WatchedItem[] = [];
  let page = 1;
  for (;;) {
    const params = new URLSearchParams({ sort, page: String(page), page_size: String(MAX_PAGE_SIZE) });
    const data = await apiRequest<WatchedPage>(`/api/me/watched?${params}`, { signal });
    items.push(...data.items);
    if (!data.has_next) return { ...data, items, page: 1, page_size: items.length, total_pages: 1, has_next: false };
    page += 1;
  }
}

// 상세 응답에는 티켓 번호와 관람일이 없어서, 이미 본 영화는 관람 목록에서 해당 기록을 찾는다.
export async function findWatchedRecord(movieId: number, signal?: AbortSignal): Promise<MovieRecord | null> {
  const data = await getWatched("recent", signal);
  return data.items.find((item) => item.movie.id === movieId)?.record ?? null;
}

// PUT /api/me/watched/{id}. 티켓 발급과 관심 해제를 서버가 한 번에 처리한다. 재호출이면 기존 티켓을 그대로 준다.
export function putWatched(movieId: number): Promise<MovieRecord> {
  return mutate(apiRequest<MovieRecord>(`/api/me/watched/${movieId}`, { method: "PUT" }));
}

// DELETE /api/me/watched/{id}. 티켓과 별점이 함께 지워지고 관심은 복구되지 않는다.
export function deleteWatched(movieId: number): Promise<void> {
  return mutate(apiRequest<void>(`/api/me/watched/${movieId}`, { method: "DELETE" }));
}

// 0.5~5.0, 0.5 단위만 유효하다. 0은 미평가가 아니므로 보내지 않는다.
export function isValidRating(value: number) {
  return Number.isFinite(value) && value >= 0.5 && value <= 5 && Number.isInteger(value * 2);
}

// PUT /api/me/watched/{id}/rating. 본문은 JSON 숫자만 보낸다. 미관람이면 409 WATCH_REQUIRED.
export function putRating(movieId: number, rating: number): Promise<MovieRecord> {
  return mutate(apiRequest<MovieRecord>(`/api/me/watched/${movieId}/rating`, { method: "PUT", body: { rating } }));
}

// DELETE /api/me/watched/{id}/rating. 별점 지우기는 0이나 null을 보내지 않고 이 요청으로만 한다.
export function deleteRating(movieId: number): Promise<void> {
  return mutate(apiRequest<void>(`/api/me/watched/${movieId}/rating`, { method: "DELETE" }));
}

// 모달의 저장 버튼 하나로 등록, 수정(PUT)과 지우기(DELETE)를 나눠 부른다.
export async function saveRating(movieId: number, rating: number | null): Promise<void> {
  if (rating === null) await deleteRating(movieId);
  else if (!isValidRating(rating)) throw new RangeError("invalid rating");
  else await putRating(movieId, rating);
}

// GET /api/me/watchlist. 내 OTT 범위에서 일부 작품 확인이 실패하면 truncated=true, total=null이다.
export function getWatchlist(query: WatchlistQuery, signal?: AbortSignal): Promise<WatchlistPage> {
  const params = new URLSearchParams({ scope: query.scope, sort: query.sort, page: String(query.page), page_size: String(MAX_PAGE_SIZE) });
  if (query.providerCodes?.length) params.set("provider_codes", query.providerCodes.join(","));
  return apiRequest(`/api/me/watchlist?${params}`, { signal });
}

// PUT /api/me/watchlist/{id}. 이미 본 영화는 409 ALREADY_WATCHED.
export function putWatchlist(movieId: number): Promise<MovieRecord> {
  return mutate(apiRequest<MovieRecord>(`/api/me/watchlist/${movieId}`, { method: "PUT" }));
}

export function deleteWatchlist(movieId: number): Promise<void> {
  return mutate(apiRequest<void>(`/api/me/watchlist/${movieId}`, { method: "DELETE" }));
}

// 기록 변경 실패 문구. 409는 상태가 바뀐 경우라 이유를 알려 주고, 나머지는 다시 시도를 안내한다.
export function recordErrorMessage(error: unknown, fallback: string): string {
  if (isApiError(error, "WATCH_REQUIRED")) return "봤어요를 먼저 눌러야 별점을 남길 수 있어요.";
  if (isApiError(error, "ALREADY_WATCHED")) return "이미 본 영화는 보고 싶은 목록에 담을 수 없어요.";
  if (isApiError(error, "AUTH_REQUIRED")) return "로그인이 필요해요. 다시 로그인해 주세요.";
  return fallback;
}

// 409는 다른 화면에서 상태가 바뀐 것이므로 최신 기록을 다시 불러오게 한다.
export function refreshOnConflict(error: unknown) {
  if (isApiError(error, "WATCH_REQUIRED", "ALREADY_WATCHED")) invalidateRecords();
}
