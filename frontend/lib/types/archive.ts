import type { MetadataStatus, MovieSummary, Page as MoviePage, PersonSummary, ProviderAvailability } from "./movie";

// API 명세 5장 관람, 관심, 별점, 티켓 DTO. 필드 이름은 API 그대로 snake_case로 둔다.
// 미관람이면 ticket_id, ticket_number, watched_date, personal_rating이 모두 null이다.
export type MovieRecord = {
  movie_id: number;
  watched: boolean;
  bookmarked: boolean;
  ticket_id: string | null;
  ticket_number: string | null;
  watched_date: string | null;
  // null만 미평가. 0.5~5.0, 0.5 단위.
  personal_rating: number | null;
};

export type WatchedItem = {
  movie: MovieSummary;
  record: MovieRecord;
  runtime_minutes: number | null;
  directors: PersonSummary[];
  primary_genre_id: number | null;
  primary_genre_name_en: string | null;
};

export type Page<T> = {
  items: T[];
  page: number;
  page_size: number;
  total: number;
  total_pages: number;
  has_next: boolean;
};

// collection_total은 필터 적용 전 고유 관람 영화 수로, 아카이브의 TICKET COLLECTION 숫자와 같다.
export type WatchedPage = Page<WatchedItem> & { collection_total: number };

export type WatchedSort = "recent" | "oldest" | "personal_rating" | "tmdb_rating";

// 보고 싶은 목록 항목. providers_status로 OTT 정보 있음, 없음, 확인 실패를 구분한다.
export type WatchlistItem = {
  movie: MovieSummary;
  bookmarked_at: string;
  providers: ProviderAvailability[];
  providers_status: MetadataStatus;
};

// 내 OTT 범위 일부 확인 실패면 truncated=true, total=null이다.
export type WatchlistPage = MoviePage<WatchlistItem>;

export type WatchlistSort = "recent" | "title" | "rating" | "release_desc";
export type WatchlistQuery = { scope: "all" | "my_ott"; sort: WatchlistSort; page: number; providerCodes?: string[] };
