import { apiRequest } from "./client";

export type Genre = { id: number; name: string };
export type Provider = { code: string; name: string; tmdb_provider_ids: number[]; logo_url: string | null; available_for_filter: boolean };

// 카탈로그 응답을 필터와 장르 화면의 원본으로 사용한다.
export function getGenres(): Promise<Genre[]> {
  return apiRequest("/api/catalog/genres");
}

export function getProviders(): Promise<Provider[]> {
  return apiRequest("/api/catalog/providers");
}
