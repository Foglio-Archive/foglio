import { apiRequest } from "./client";
import type { HomeSectionId, SectionPage } from "@/lib/types/movie";

export type HomeOptions = { page?: number; period?: "day" | "week"; providerCodes?: string[]; genreId?: number; themeId?: string };

// 홈 행과 더보기의 기본 크기, 조건, 서버 정렬을 하나로 유지한다.
export function getHomeSection(section: HomeSectionId, options: HomeOptions = {}): Promise<SectionPage> {
  const params = new URLSearchParams({ page: String(options.page ?? 1), page_size: "20" });
  if (options.period) params.set("period", options.period);
  if (options.providerCodes?.length) params.set("provider_codes", options.providerCodes.join(","));
  if (options.genreId) params.set("genre_id", String(options.genreId));
  if (options.themeId) params.set("theme_id", options.themeId);
  return apiRequest(`/api/home/sections/${section}?${params}`);
}
