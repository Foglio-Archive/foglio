import { apiRequest } from "./client";
import { isApiError } from "./errors";
import { invalidateRecords } from "./records";
import type { ArtistPage, ArtistRole, ArtistSort, FavoriteArtist, TasteReport } from "@/lib/types/taste";

// 인원수는 서버 counts, 개인 관람작 수는 각 카드의 watched_count를 사용한다.
export function getArtists(role: ArtistRole, sort: ArtistSort, page: number, signal?: AbortSignal): Promise<ArtistPage> {
  const params = new URLSearchParams({ role, sort, page: String(page), page_size: "20" });
  return apiRequest(`/api/me/artists?${params}`, { signal });
}

// DELETE의 빈 본문은 공통 클라이언트에 맡기고, 성공 후 기존 기록 구독자까지 갱신한다.
export async function setFavoriteArtist(personId: number, favorite: boolean): Promise<void> {
  await apiRequest<FavoriteArtist | void>(`/api/me/artists/${personId}`, { method: favorite ? "PUT" : "DELETE" });
  invalidateRecords();
}

// 전체 기간은 year 자체를 생략한다.
export function getTasteReport(year: number | null, signal?: AbortSignal): Promise<TasteReport> {
  return apiRequest(`/api/me/report${year === null ? "" : `?year=${year}`}`, { signal });
}

// 정상 빈 목록과 외부 메타데이터 장애를 다른 문구로 안내한다.
export function tasteErrorMessage(error: unknown, fallback: string): string {
  if (isApiError(error) && (error.status === 502 || error.status === 503)) return "영화 정보를 확인하는 서비스가 잠시 응답하지 않아요. 다시 시도해 주세요.";
  if (isApiError(error, "AUTH_REQUIRED")) return "로그인이 필요해요. 다시 로그인해 주세요.";
  return fallback;
}
