import { apiRequest } from "./client";
import type { MovieSummary, Page, PersonSummary } from "@/lib/types/movie";

export type PersonDetail = PersonSummary & { birthday: string | null; birthplace: string | null; biography: string | null; favorite: boolean; available_roles: string[] };
export type FilmographySort = "release_desc" | "release_asc" | "popular" | "rating";
export type FilmographyItem = { movie: MovieSummary; roles: string[]; characters: string[]; jobs: string[] };

// 상세의 인물 링크를 실제 인물과 필모그래피에 연결한다.
export function getPerson(id: number, signal?: AbortSignal): Promise<PersonDetail> {
  return apiRequest(`/api/people/${id}`, { signal });
}

// 필모그래피도 서버의 다음 페이지 유무를 그대로 사용한다.
export function getPersonMovies(id: number, page: number, role = "all", watched = "all", sort: FilmographySort = "release_desc", signal?: AbortSignal): Promise<Page<FilmographyItem>> {
  const params = new URLSearchParams({ page: String(page), page_size: "20", role, watched, sort });
  return apiRequest(`/api/people/${id}/movies?${params}`, { signal });
}
