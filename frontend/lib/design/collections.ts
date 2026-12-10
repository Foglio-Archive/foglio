import type { SearchSort } from "@/lib/api/movies";
import type { Page, SectionItem, SectionState } from "@/lib/types/movie";
import { GENRES } from "@/lib/design/genres";

export type DiscoverSection = "taste" | "now-playing" | "upcoming" | "artists" | "classics";
export type DiscoverCollection = { section: DiscoverSection } | { genreId: number } | { themeId: string };
export type DiscoverPage = Page<SectionItem> & { state?: SectionState };

export const SECTIONS: Record<DiscoverSection, { title: string; subtitle: string; sort: SearchSort; count: string }> = {
  taste: { title: "당신의 취향을 담은 영화", subtitle: "선호 장르와 관람 기록을 바탕으로 골라낸 작품", sort: "popular", count: "추천 작품" },
  "now-playing": { title: "현재 상영 중인 영화", subtitle: "지금 국내 극장에서 만날 수 있는 작품", sort: "release_desc", count: "전체 작품" },
  upcoming: { title: "개봉을 기다리는 영화", subtitle: "국내 개봉일과 함께 미리 만나는 기대작", sort: "release_asc", count: "개봉 예정 작품" },
  artists: { title: "좋아하는 아티스트의 작품", subtitle: "즐겨찾기한 감독과 배우의 전체 작품", sort: "popular", count: "전체 작품" },
  classics: { title: "아직 만나지 못한 명작", subtitle: "아직 관람하지 않은 높은 평점의 영화", sort: "rating", count: "전체 작품" },
};

export const CURATIONS = [
  { id: "lingering", title: "여운이 오래 남는 영화", description: "인연과 선택에 관한 이야기", image: "genre-romance.png" },
  { id: "space", title: "우주로 떠나는 영화", description: "미지의 세계를 탐험하는 SF", image: "theme-space.png" },
  { id: "visual", title: "영상미에 빠져드는 순간", description: "화면 속 풍경이 기억에 남는 작품", image: "genre-adventure.png" },
] as const;

// 홈과 동일한 장르 ID와 순서를 유지하고 더보기에서만 시안의 짧은 이름을 사용한다.
const GENRE_ORDER = [878, 10749, 12, 35, 53, 18, 28, 16, 80, 99, 10751, 14, 36, 27, 10402, 9648, 10770, 10752, 37];
const GENRE_ART = ["genre-sf.png", "genre-romance.png", "genre-adventure.png", "genre-comedy.png", "genre-thriller.png", "genre-drama.png"];
export const DISCOVER_GENRES = GENRE_ORDER.flatMap((id, index) => {
  const genre = GENRES.find((item) => item.id === id);
  return genre ? [{ ...genre, name: id === 878 ? "SF" : id === 10770 ? "TV 영화" : genre.name, image: GENRE_ART[index] ?? null }] : [];
});

