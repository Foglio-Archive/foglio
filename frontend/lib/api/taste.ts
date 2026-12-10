import { apiRequest } from "./client";
import { isApiError } from "./errors";
import { invalidateRecords } from "./records";
import type { ArtistPage, ArtistRole, ArtistSort, FavoriteArtist, TasteAnalysis, TasteReport } from "@/lib/types/taste";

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

// 통계를 조회한 기간과 revision을 그대로 보내야 서버가 같은 기록 기준으로 분석한다(REPORT_CHANGED 방지).
export function analyzeTaste(year: number | null, reportRevision: string, signal?: AbortSignal): Promise<TasteAnalysis> {
  return apiRequest("/api/ai/taste", { method: "POST", body: { year, report_revision: reportRevision }, signal });
}

// 분석 실패는 통계와 따로 안내한다. 다시 눌러도 같은 결과인 오류는 재시도를 숨긴다.
export function tasteAnalysisError(error: unknown): { message: string; retryable: boolean } {
  if (isApiError(error, "NO_WATCH_HISTORY")) return { message: "이 기간에는 관람 기록이 없어 분석할 수 없어요.", retryable: false };
  if (isApiError(error, "AUTH_REQUIRED")) return { message: "로그인이 필요해요. 다시 로그인해 주세요.", retryable: false };
  if (isApiError(error, "ONBOARDING_REQUIRED")) return { message: "초기 설정을 먼저 완료해 주세요.", retryable: false };
  if (isApiError(error, "RATE_LIMITED")) {
    const seconds = isApiError(error) ? error.retryAfter : null;
    return { message: seconds ? `요청이 많아요. ${seconds}초 뒤에 다시 시도해 주세요.` : "요청이 많아요. 잠시 뒤에 다시 시도해 주세요.", retryable: true };
  }
  return { message: "키노가 지금 분석하지 못했어요. 다시 시도해 주세요.", retryable: true };
}
