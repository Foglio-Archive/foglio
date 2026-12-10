import { apiRequest } from "./client";
import type { MovieSummary, Page, PersonSummary } from "@/lib/types/movie";

export type PersonDetail = PersonSummary & { birthday: string | null; birthplace: string | null; biography: string | null; favorite: boolean; available_roles: string[] };
export type FilmographyItem = { movie: MovieSummary; roles: string[]; characters: string[]; jobs: string[] };

// 상세의 인물 링크를 실제 인물과 필모그래피에 연결한다.
export function getPerson(id: number): Promise<PersonDetail> {
  return apiRequest(`/api/people/${id}`);
}

// 필모그래피도 서버의 다음 페이지 유무를 그대로 사용한다.
export function getPersonMovies(id: number, page: number): Promise<Page<FilmographyItem>> {
  return apiRequest(`/api/people/${id}/movies?page=${page}&page_size=20`);
}
