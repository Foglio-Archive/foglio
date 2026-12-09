// 팀 노션 03 API 설계 3장, 4장의 영화 목록 DTO. 필드 이름은 API 그대로 snake_case로 둔다.
export type MovieSummary = {
  id: number;
  title: string;
  original_title: string;
  release_date: string | null;
  release_year: number | null;
  poster_url: string | null;
  poster_path?: string | null;
  backdrop_url: string | null;
  genre_ids: number[];
  rating: number | null;
  vote_count: number;
  popularity: number;
  watched: boolean;
  bookmarked: boolean;
  personal_rating: number | null;
};

export type HomeSectionId =
  | "popular"
  | "my_ott"
  | "trending"
  | "taste"
  | "now_playing"
  | "upcoming"
  | "artists"
  | "genres"
  | "classics"
  | "curation";

export type SectionState = "normal" | "empty" | "no_preferences" | "no_subscriptions";

// 섹션마다 붙는 부가 정보. 순위는 trending, 추천 이유는 taste, 국내 개봉일은 upcoming에서 쓴다.
export type SectionItem = MovieSummary & {
  rank?: number;
  reason?: string;
  kr_release_date?: string | null;
};

export type SectionPage = {
  section: HomeSectionId;
  state: SectionState;
  items: SectionItem[];
  page: number;
  page_size: number;
  total: number | null;
  total_pages: number | null;
  has_next: boolean;
};
