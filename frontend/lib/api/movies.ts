import { apiRequest } from "./client";
import type { MovieDetail, MovieSummary, Page } from "@/lib/types/movie";
import type { ProviderCode } from "@/lib/types/auth";

export type SearchSort = "popular" | "rating" | "release_desc" | "release_asc";
export type SearchQuery = { q: string; genreIds: number[]; scope: "all" | "my_ott"; providerCodes: ProviderCode[]; sort: SearchSort; page: number };
// 검색어가 배우·감독 이름과 같으면 그 사람의 영화가 앞에 오고 matched_person이 채워진다.
export type SearchPage = Page<MovieSummary> & { matched_person?: { id: number; name: string } | null };
export type SearchSuggestion = { suggestion: string | null; kind: "movie" | "person" | null };

// 필터는 서버 계약 그대로 보내며 미구독 OTT 오류도 호출자에게 전달한다.
export function searchMovies(query: SearchQuery): Promise<SearchPage> {
  const params = new URLSearchParams({ scope: query.scope, sort: query.sort, page: String(query.page), page_size: "20" });
  if (query.q.trim()) params.set("q", query.q.trim());
  if (query.genreIds.length) params.set("genre_ids", query.genreIds.join(","));
  if (query.providerCodes.length) params.set("provider_codes", query.providerCodes.join(","));
  return apiRequest(`/api/movies?${params}`);
}

// 결과가 거의 없을 때 오타를 고친 검색어를 AI에 묻는다. 고칠 게 없으면 suggestion이 null이다.
export function suggestSearch(q: string, signal?: AbortSignal): Promise<SearchSuggestion> {
  return apiRequest("/api/ai/search/suggest", { method: "POST", body: { q }, signal });
}

// 상세와 유사 작품은 각각 재시도할 수 있게 별도 요청으로 둔다.
export function getMovieDetail(id: number, signal?: AbortSignal): Promise<MovieDetail> {
  return apiRequest(`/api/movies/${id}`, { signal });
}

export function getSimilar(id: number): Promise<Page<MovieSummary>> {
  return apiRequest(`/api/movies/${id}/similar?page=1&page_size=20`);
}
