import { ApiError } from "@/lib/api/errors";
import type { ProviderCode } from "@/lib/types/auth";
import type { HomeSectionId, MovieSummary, SectionItem, SectionPage } from "@/lib/types/movie";

// mock: Web 홈 API(GET /api/home/sections/{section})가 나오기 전까지 홈 화면을 확인하는 가짜 응답이다.
// 영화 ID, 제목, 개봉 연도, 장르, 러닝타임은 실제 값이고 평점, 평가 수, 줄거리, OTT, 순위, 개봉 예정일은 예시 값이다.
// TMDB 포스터 경로는 이미지 응답과 작품 표지를 확인한 값만 사용한다.
// 실제 API가 연결되면 이 파일을 지운다.

const POSTER_PATHS: Record<number, string> = {
  278: "/9cqNxx0GxF0bflZmeSMuL5tnGzr.jpg",
  496243: "/7IiTTgloJzvGI1TAYymCfbfl3vT.jpg",
  157336: "/gEU2QniE6E77NI6lCU6MxlNBvIx.jpg",
  666277: "/k3waqVXSnvCZWfJYNtdamTgTtTA.jpg",
  693134: "/1pdfLvkbY9ohJlCjQH2CZjjYVvJ.jpg",
  120467: "/eWdyYQreja6JGCzqHWXpWHDrrPo.jpg",
  49047: "/kZ2nZw8D681aphje8NJi8EfbL1U.jpg",
  27205: "/oYuLEt3zVCKq57qu2F8dT7NIa6f.jpg",
  329865: "/x2FJsf1ElAgr63Y3PNPtJrcmpoe.jpg",
  286217: "/5BHuvQ6p9kfc091Z8RiFNhCwL4b.jpg",
};

const LATENCY_MS = 400;
const wait = () => new Promise((resolve) => setTimeout(resolve, LATENCY_MS));

function movie(id: number, title: string, original: string, year: number, genres: number[], rating: number, votes: number): MovieSummary {
  return {
    id,
    title,
    original_title: original,
    release_date: `${year}-01-01`,
    release_year: year,
    poster_url: null,
    poster_path: POSTER_PATHS[id] ?? null,
    backdrop_url: null,
    genre_ids: genres,
    rating,
    vote_count: votes,
    popularity: votes / 100,
    watched: false,
    bookmarked: false,
    personal_rating: null,
  };
}

export const MOVIES: MovieSummary[] = [
  movie(157336, "인터스텔라", "Interstellar", 2014, [12, 18, 878], 4.7, 36000),
  movie(666277, "패스트 라이브즈", "Past Lives", 2023, [18, 10749], 4.3, 127916),
  movie(693134, "듄: 파트 투", "Dune: Part Two", 2024, [878, 12], 4.4, 6800),
  movie(120467, "그랜드 부다페스트 호텔", "The Grand Budapest Hotel", 2014, [35, 18], 4.1, 15000),
  movie(49047, "그래비티", "Gravity", 2013, [878, 53], 3.6, 14000),
  movie(27205, "인셉션", "Inception", 2010, [28, 878, 12], 4.2, 37000),
  movie(329865, "컨택트", "Arrival", 2016, [18, 878, 9648], 3.8, 18000),
  movie(286217, "마션", "The Martian", 2015, [18, 12, 878], 3.9, 20000),
];

// 순위 두 번째 페이지까지 확인할 수 있도록 인기 캐러셀과 별도로 열 편을 채운다.
export const RANKING_MOVIES = [...MOVIES,
  movie(278, "쇼생크 탈출", "The Shawshank Redemption", 1994, [18, 80], 4.7, 28000),
  movie(496243, "기생충", "Parasite", 2019, [35, 53, 18], 4.3, 19000),
];

// 인기 캐러셀 확장 카드에 쓰는 상세 정보(예시). 실제로는 GET /api/movies/{id}에서 받는다.
export type MovieBrief = { runtime_minutes: number; overview: string; provider_codes: ProviderCode[] };

export const BRIEFS: Record<number, MovieBrief> = {
  157336: { runtime_minutes: 169, overview: "황폐해진 지구를 떠나 새 터전을 찾아 우주로 나선 탐사대의 이야기.", provider_codes: ["netflix", "wavve", "coupang_play"] },
  666277: { runtime_minutes: 106, overview: "어린 시절 헤어진 나영과 해성은 24년이 지나 뉴욕에서 다시 만난다.", provider_codes: ["netflix", "disney_plus", "wavve", "watcha"] },
  693134: { runtime_minutes: 166, overview: "사막 행성 아라키스에서 이어지는 폴의 선택과 전쟁.", provider_codes: ["coupang_play", "wavve"] },
  120467: { runtime_minutes: 100, overview: "전설적인 호텔 지배인과 로비 보이가 휘말린 그림 도난 사건.", provider_codes: ["disney_plus"] },
  49047: { runtime_minutes: 91, overview: "우주 사고로 홀로 남겨진 의료 엔지니어의 귀환기.", provider_codes: ["netflix"] },
  27205: { runtime_minutes: 148, overview: "타인의 꿈에 들어가 생각을 심는 작전에 나선 사람들.", provider_codes: ["netflix", "tving"] },
  329865: { runtime_minutes: 116, overview: "지구에 도착한 외계 존재와 대화를 시도하는 언어학자.", provider_codes: ["watcha"] },
  286217: { runtime_minutes: 141, overview: "화성에 홀로 남은 식물학자의 생존 기록.", provider_codes: ["disney_plus"] },
};

// 예시 사용자의 구독 OTT. 실제로는 GET /api/me/settings의 provider_codes를 쓴다.
export const MOCK_SUBSCRIPTIONS: ProviderCode[] = ["netflix", "disney_plus", "wavve", "apple_tv"];

export type MockState = "normal" | "loading" | "empty" | "error";

function page(section: HomeSectionId, items: SectionItem[]): SectionPage {
  return { section, state: items.length ? "normal" : "empty", items, page: 1, page_size: 20, total: items.length, total_pages: 1, truncated: false, has_next: false };
}

function rotate<T>(list: T[], by: number): T[] {
  return [...list.slice(by), ...list.slice(0, by)];
}

// KST 오늘 날짜에 days를 더한 YYYY-MM-DD. 개봉 예정 예시 날짜를 늘 미래로 두려고 쓴다.
function kstDate(days: number): string {
  const kst = new Date(Date.now() + 9 * 3600_000 + days * 86_400_000);
  return kst.toISOString().slice(0, 10);
}

type Options = { period?: "day" | "week"; providerCodes?: ProviderCode[]; mockState?: MockState };

export async function getHomeSection(section: HomeSectionId, options: Options = {}): Promise<SectionPage> {
  if (options.mockState === "loading") return new Promise(() => {});
  await wait();
  if (options.mockState === "error") throw new ApiError(503, "UPSTREAM_UNAVAILABLE");
  if (options.mockState === "empty") return page(section, []);

  switch (section) {
    case "trending": {
      const list = options.period === "week" ? rotate(RANKING_MOVIES, 3) : RANKING_MOVIES;
      return page(section, list.map((m, i) => ({ ...m, rank: i + 1 })));
    }
    case "my_ott": {
      const codes = options.providerCodes ?? MOCK_SUBSCRIPTIONS;
      return page(section, MOVIES.filter((m) => BRIEFS[m.id].provider_codes.some((code) => codes.includes(code))));
    }
    case "now_playing":
      return page(section, rotate(MOVIES, 2));
    case "upcoming":
      return page(section, rotate(MOVIES, 4).map((m, i) => ({ ...m, kr_release_date: kstDate(i * 5 + 3) })));
    case "taste":
      return page(section, rotate(MOVIES, 5).map((m) => ({ ...m, reason: m.genre_ids.includes(878) ? "선호 장르 공상과학" : "높은 별점 작품과 비슷해요" })));
    case "classics":
      return page(section, [...MOVIES].sort((a, b) => (b.rating ?? 0) - (a.rating ?? 0)));
    default:
      return page(section, MOVIES);
  }
}

export async function getMovieBrief(movieId: number): Promise<MovieBrief> {
  await wait();
  const brief = BRIEFS[movieId];
  if (!brief) throw new ApiError(404, "MOVIE_NOT_FOUND");
  return brief;
}
