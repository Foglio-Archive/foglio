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

export type MetadataStatus = "available" | "empty" | "unavailable";

export type PersonSummary = {
  id: number;
  name: string;
  original_name: string | null;
  profile_url: string | null;
  roles: string[];
};

export type ProviderAvailability = {
  provider_id: number;
  code: string | null;
  name: string;
  logo_url: string | null;
  types: string[];
  subscribed: boolean;
};

export type Trailer = {
  site: "YouTube";
  key: string;
  language: string;
  official: boolean;
};

// 부분 메타데이터 실패를 전체 상세 조회 실패와 구분한다.
export type MovieDetail = MovieSummary & {
  overview: string;
  runtime_minutes: number | null;
  genres: { id: number; name: string }[];
  kr_release_date: string | null;
  certification: string | null;
  directors: PersonSummary[];
  cast: PersonSummary[];
  providers: ProviderAvailability[];
  providers_status: MetadataStatus;
  trailer: Trailer | null;
  trailer_status: MetadataStatus;
  release_status: MetadataStatus;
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
  rank?: number | null;
  reason?: string | null;
  kr_release_date?: string | null;
  related_artists?: PersonSummary[] | null;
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
  truncated: boolean;
};

export type Page<T> = { items: T[]; page: number; page_size: number; total: number | null; total_pages: number | null; has_next: boolean; truncated: boolean };
