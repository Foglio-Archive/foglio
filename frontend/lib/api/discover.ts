import { getHomeSection } from "./home";
import type { SearchQuery } from "./movies";
import type { DiscoverCollection, DiscoverPage } from "@/lib/design/collections";

// 홈 더보기(장르 포함)는 홈과 같은 섹션 계약으로 요청해 품질 필터, 작품 구성, 정렬을 홈과 맞춘다.
// 사용자가 장르를 직접 고르는 일반 탐색(/search)은 영화 검색 계약(/api/movies)을 그대로 쓴다.
export function getDiscoverMovies(collection: DiscoverCollection, query: SearchQuery, params: URLSearchParams): Promise<DiscoverPage> {
  if ("genreId" in collection) return getHomeSection("genres", { page: query.page, genreId: collection.genreId });
  if ("themeId" in collection) return getHomeSection("curation", { page: query.page, themeId: collection.themeId });
  const section = collection.section === "now-playing" ? "now_playing" : collection.section;
  return getHomeSection(section, { page: query.page, period: params.get("period") === "week" ? "week" : undefined, providerCodes: query.providerCodes });
}
