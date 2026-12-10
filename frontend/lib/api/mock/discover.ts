import { ApiError } from "@/lib/api/errors";
import { BRIEFS, getHomeSection, RANKING_MOVIES, type MockState } from "@/lib/api/mock/home";
import type { SearchPage, SearchQuery, SearchSort } from "@/lib/api/mock/search";
import { GENRES } from "@/lib/design/genres";
import type { ProviderCode } from "@/lib/types/auth";
import type { SectionItem } from "@/lib/types/movie";

export type DiscoverSection = "taste" | "now-playing" | "upcoming" | "artists" | "classics";
export type DiscoverCollection = { section: DiscoverSection } | { genreId: number } | { themeId: string };
export type DiscoverPage = Omit<SearchPage, "items"> & { items: SectionItem[] };

export const SECTIONS: Record<DiscoverSection, { title: string; subtitle: string; sort: SearchSort; count: string }> = {
  taste: { title: "당신의 취향을 담은 영화", subtitle: "선호 장르와 관람 기록을 바탕으로 골라낸 작품", sort: "popular", count: "추천 작품" },
  "now-playing": { title: "현재 상영 중인 영화", subtitle: "지금 국내 극장에서 만날 수 있는 작품", sort: "release_desc", count: "전체 작품" },
  upcoming: { title: "개봉을 기다리는 영화", subtitle: "국내 개봉일과 함께 미리 만나는 기대작", sort: "release_asc", count: "개봉 예정 작품" },
  artists: { title: "좋아하는 아티스트의 작품", subtitle: "즐겨찾기한 감독과 배우의 전체 작품", sort: "popular", count: "전체 작품" },
  classics: { title: "아직 만나지 못한 명작", subtitle: "아직 관람하지 않은 높은 평점의 영화", sort: "rating", count: "전체 작품" },
};

export const CURATIONS = [
  { id: "lingering", title: "여운이 오래 남는 영화", description: "인연과 선택에 관한 이야기", image: "genre-romance.png", movieIds: [329865, 666277] },
  { id: "space", title: "우주로 떠나는 영화", description: "미지의 세계를 탐험하는 SF", image: "theme-space.png", movieIds: [329865, 286217, 49047, 157336] },
  { id: "visual", title: "영상미에 빠져드는 순간", description: "화면 속 풍경이 기억에 남는 작품", image: "genre-adventure.png", movieIds: [157336, 693134, 120467] },
] as const;

export const ARTISTS = [
  { id: "525", name: "크리스토퍼 놀란", movieIds: [157336, 27205] },
  { id: "2518227", name: "셀린 송", movieIds: [666277] },
  { id: "137427", name: "드니 빌뇌브", movieIds: [693134, 329865] },
];

// 홈과 동일한 장르 ID와 순서를 유지하고 더보기에서만 시안의 짧은 이름을 사용한다.
const GENRE_ORDER = [878, 10749, 12, 35, 53, 18, 28, 16, 80, 99, 10751, 14, 36, 27, 10402, 9648, 10770, 10752, 37];
const GENRE_ART = ["genre-sf.png", "genre-romance.png", "genre-adventure.png", "genre-comedy.png", "genre-thriller.png", "genre-drama.png"];
export const DISCOVER_GENRES = GENRE_ORDER.flatMap((id, index) => {
  const genre = GENRES.find((item) => item.id === id);
  return genre ? [{ ...genre, name: id === 878 ? "SF" : id === 10770 ? "TV 영화" : genre.name, image: GENRE_ART[index] ?? null }] : [];
});

// 테마별 선택 작품과 홈의 섹션 목록을 재사용한다. 작품 ID를 복제해 수량을 부풀리지 않는다.
async function collectionItems(collection: DiscoverCollection): Promise<SectionItem[]> {
  if ("genreId" in collection) return RANKING_MOVIES.filter((movie) => movie.genre_ids.includes(collection.genreId));
  if ("themeId" in collection) {
    const theme = CURATIONS.find((item) => item.id === collection.themeId);
    return (theme?.movieIds ?? []).flatMap((id) => RANKING_MOVIES.filter((movie) => movie.id === id));
  }
  const section = collection.section === "now-playing" ? "now_playing" : collection.section;
  if (section === "artists") return ARTISTS.flatMap((artist) => artist.movieIds).filter((id, index, ids) => ids.indexOf(id) === index).flatMap((id) => RANKING_MOVIES.filter((movie) => movie.id === id));
  const result = await getHomeSection(section);
  if (section === "classics") return result.items.filter((movie) => !movie.watched);
  // 추천 작품은 시안의 편집 순서를 우선한다.
  if (section === "taste") {
    const reasons: Record<number, string> = {
      329865: "선호 장르, SF", 27205: "높은 별점 작품과 유사", 286217: "선호 장르, 모험",
      49047: "선호 장르, SF", 157336: "선호 장르, SF", 693134: "선호 장르, SF",
    };
    return [329865, 27205, 286217, 49047, 157336, 693134].flatMap((id) => result.items.filter((movie) => movie.id === id).map((movie) => ({ ...movie, reason: reasons[id] })));
  }
  return result.items;
}

// 필터는 장르 내부 OR, 장르와 구독 OTT 사이는 AND로 적용하며 변경된 조건에 맞춰 페이지를 보정한다.
export async function getDiscoverMovies(collection: DiscoverCollection, query: SearchQuery, options: { mockState: MockState; subscriptions: ProviderCode[]; artistId?: string }): Promise<DiscoverPage> {
  if (options.mockState === "loading") return new Promise(() => {});
  await new Promise((resolve) => setTimeout(resolve, 300));
  if (options.mockState === "error") throw new ApiError(503, "UPSTREAM_UNAVAILABLE");
  const empty = (state: DiscoverPage["state"]): DiscoverPage => ({ items: [], page: 1, page_size: 20, total: 0, total_pages: 0, has_next: false, state });
  if (query.scope === "my_ott" && !options.subscriptions.length) return empty("no_subscriptions");
  if (options.mockState === "empty") return empty("normal");
  // 탐색의 내 OTT 범위는 개별 선택 없이 구독 서비스 전체를 포함한다.
  const providers = query.scope === "my_ott" ? options.subscriptions : [];
  const artist = ARTISTS.find((item) => item.id === options.artistId);
  const items = (await collectionItems(collection)).filter((movie) => {
    if (query.genreIds.length && !movie.genre_ids.some((id) => query.genreIds.includes(id))) return false;
    if (query.scope === "my_ott" && !(BRIEFS[movie.id]?.provider_codes ?? []).some((code) => providers.includes(code))) return false;
    return !artist || artist.movieIds.includes(movie.id);
  });
  // 추천은 편집 순서를 지키고, 나머지는 결측값을 끝에 두는 안정 정렬을 사용한다.
  const recommended = query.sort === "popular" && ("themeId" in collection || ("section" in collection && ["taste", "artists"].includes(collection.section)));
  if (!recommended) {
    const value = (movie: SectionItem): number | null => query.sort === "rating" ? movie.rating : query.sort === "popular" ? movie.popularity : movie.kr_release_date || movie.release_date ? Date.parse(movie.kr_release_date ?? movie.release_date!) : null;
    items.sort((a, b) => {
      const x = value(a), y = value(b);
      if (x === null) return y === null ? a.id - b.id : 1;
      if (y === null) return -1;
      return (query.sort === "release_asc" ? x - y : y - x) || a.id - b.id;
    });
  }
  const totalPages = Math.ceil(items.length / 20);
  const page = Math.min(Math.max(1, Math.floor(query.page)), Math.max(1, totalPages));
  return { items: items.slice((page - 1) * 20, page * 20), page, page_size: 20, total: items.length, total_pages: totalPages, has_next: page < totalPages, state: "normal" };
}
