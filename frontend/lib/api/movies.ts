import { apiRequest } from "./client";
import type { MovieDetail, MovieSummary, Page } from "@/lib/types/movie";
import type { ProviderCode } from "@/lib/types/auth";

export type SearchSort = "popular" | "rating" | "release_desc" | "release_asc";
export type SearchQuery = { q: string; genreIds: number[]; scope: "all" | "my_ott"; providerCodes: ProviderCode[]; sort: SearchSort; page: number };
export type SearchPage = Page<MovieSummary>;

// 필터는 서버 계약 그대로 보내며 미구독 OTT 오류도 호출자에게 전달한다.
export function searchMovies(query: SearchQuery): Promise<SearchPage> {
  const params = new URLSearchParams({ scope: query.scope, sort: query.sort, page: String(query.page), page_size: "20" });
  if (query.q.trim()) params.set("q", query.q.trim());
  if (query.genreIds.length) params.set("genre_ids", query.genreIds.join(","));
  if (query.providerCodes.length) params.set("provider_codes", query.providerCodes.join(","));
  return apiRequest(`/api/movies?${params}`);
}

// 상세와 유사 작품은 각각 재시도할 수 있게 별도 요청으로 둔다.
export function getMovieDetail(id: number, signal?: AbortSignal): Promise<MovieDetail> {
  return apiRequest(`/api/movies/${id}`, { signal });
}

export function getSimilar(id: number): Promise<Page<MovieSummary>> {
  return apiRequest(`/api/movies/${id}/similar?page=1&page_size=20`);
}
