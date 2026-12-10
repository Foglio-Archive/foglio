import { getHomeSection } from "./home";
import { searchMovies, type SearchQuery } from "./movies";
import type { DiscoverCollection, DiscoverPage } from "@/lib/design/collections";

// 홈 더보기는 같은 섹션 계약, 장르 탐색은 영화 검색 계약으로 요청한다.
export function getDiscoverMovies(collection: DiscoverCollection, query: SearchQuery, params: URLSearchParams): Promise<DiscoverPage> {
  if ("genreId" in collection) return searchMovies({ ...query, genreIds: [collection.genreId, ...query.genreIds.filter((id) => id !== collection.genreId)] });
  if ("themeId" in collection) return getHomeSection("curation", { page: query.page, themeId: collection.themeId });
  const section = collection.section === "now-playing" ? "now_playing" : collection.section;
  return getHomeSection(section, { page: query.page, period: params.get("period") === "week" ? "week" : undefined, providerCodes: query.providerCodes });
}
