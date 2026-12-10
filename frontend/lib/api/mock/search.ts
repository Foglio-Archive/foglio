import { ApiError } from "@/lib/api/errors";
import { BRIEFS, MOCK_SUBSCRIPTIONS, RANKING_MOVIES, type MockState } from "@/lib/api/mock/home";
import type { Page } from "@/lib/types/archive";
import type { ProviderCode } from "@/lib/types/auth";
import type { MovieSummary } from "@/lib/types/movie";

// mock: Web 탐색 API(GET /api/movies)가 나오기 전까지 WF-05를 확인하는 가짜 응답이다.
// 쿼리 규칙은 API 설계 4-1의 탐색 쿼리 규칙을 따른다. 실제 API가 연결되면 이 파일을 지운다.

export type SearchScope = "all" | "my_ott";
export type SearchSort = "popular" | "rating" | "release_desc" | "release_asc";

export type SearchQuery = {
  q: string;
  scope: SearchScope;
  genreIds: number[];
  providerCodes: ProviderCode[];
  sort: SearchSort;
  page: number;
};

export type SearchPage = Page<MovieSummary> & { state: "normal" | "no_subscriptions" };

export const SEARCH_PAGE_SIZE = 20;
const LATENCY_MS = 300;

// 예시 사용자의 구독 OTT. 실제로는 GET /api/me/settings의 provider_codes를 쓴다.
export function mockSubscriptions(mockSubs: string | null): ProviderCode[] {
  return mockSubs === "none" ? [] : MOCK_SUBSCRIPTIONS;
}

// 공백과 대소문자를 무시하고 한국어 제목과 원제 모두에서 찾는다.
function matches(movie: MovieSummary, q: string): boolean {
  const needle = q.replace(/\s+/g, "").toLowerCase();
  return [movie.title, movie.original_title].some((text) => text.replace(/\s+/g, "").toLowerCase().includes(needle));
}

// 개봉일과 평점이 없는 작품은 정렬 방향과 상관없이 끝에 두고, 같은 값은 영화 ID로 정한다.
function compare(sort: SearchSort) {
  const value = (movie: MovieSummary): number | null => {
    if (sort === "popular") return movie.popularity;
    if (sort === "rating") return movie.rating;
    return movie.release_date ? Date.parse(movie.release_date) : movie.release_year ? Date.UTC(movie.release_year, 0, 1) : null;
  };
  const ascending = sort === "release_asc";
  return (a: MovieSummary, b: MovieSummary) => {
    const x = value(a);
    const y = value(b);
    if (x === null && y === null) return a.id - b.id;
    if (x === null) return 1;
    if (y === null) return -1;
    if (x !== y) return ascending ? x - y : y - x;
    return a.id - b.id;
  };
}

export async function searchMovies(query: SearchQuery, options: { mockState?: MockState; subscriptions: ProviderCode[] }): Promise<SearchPage> {
  if (options.mockState === "loading") return new Promise(() => {});
  await new Promise((resolve) => setTimeout(resolve, LATENCY_MS));
  if (options.mockState === "error") throw new ApiError(502, "UPSTREAM_UNAVAILABLE");

  // 개별 OTT는 내 OTT 범위에서만, 그리고 본인 구독의 부분집합일 때만 허용한다(API 4-1, 400).
  if (query.providerCodes.length && (query.scope !== "my_ott" || query.providerCodes.some((code) => !options.subscriptions.includes(code)))) {
    throw new ApiError(400, "INVALID_PROVIDER_FILTER");
  }
  const empty = (state: SearchPage["state"]): SearchPage => ({ items: [], page: 1, page_size: SEARCH_PAGE_SIZE, total: 0, total_pages: 0, has_next: false, state });
  if (query.scope === "my_ott" && options.subscriptions.length === 0) return empty("no_subscriptions");
  if (options.mockState === "empty") return empty("normal");

  const q = query.q.trim().slice(0, 100);
  const providers = query.scope === "my_ott" ? (query.providerCodes.length ? query.providerCodes : options.subscriptions) : [];
  const filtered = RANKING_MOVIES.filter((movie) => {
    if (q && !matches(movie, q)) return false;
    // 장르를 여러 개 고르면 하나라도 맞는 작품을 보여 준다(OR).
    if (query.genreIds.length && !movie.genre_ids.some((id) => query.genreIds.includes(id))) return false;
    if (providers.length && !(BRIEFS[movie.id]?.provider_codes ?? []).some((code) => providers.includes(code))) return false;
    return true;
  }).sort(compare(query.sort));

  const totalPages = Math.max(1, Math.ceil(filtered.length / SEARCH_PAGE_SIZE));
  const page = Math.min(Math.max(1, query.page), totalPages);
  const items = filtered.slice((page - 1) * SEARCH_PAGE_SIZE, page * SEARCH_PAGE_SIZE);
  return { items, page, page_size: SEARCH_PAGE_SIZE, total: filtered.length, total_pages: totalPages, has_next: page < totalPages, state: "normal" };
}
