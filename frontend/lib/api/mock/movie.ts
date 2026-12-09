import { ApiError } from "@/lib/api/errors";
import { BRIEFS, MOCK_SUBSCRIPTIONS, MOVIES, type MockState } from "@/lib/api/mock/home";
import { findGenre } from "@/lib/design/genres";
import { PROVIDERS } from "@/lib/design/providers";
import type { MovieDetail, MovieSummary, PersonSummary } from "@/lib/types/movie";

// 인물과 플랫폼 ID는 화면 연결용 예시 값이며 실제 메타데이터 ID가 아니다.
// 공식 예고편 YouTube 키(확인된 것만). 나머지는 예고편 없음 상태를 보여 준다.
const TRAILER_KEYS: Record<number, string> = { 157336: "zSWdZVtXT7E" };

export const DIRECTORS: Record<number, PersonSummary> = {
  157336: { id: 1, name: "크리스토퍼 놀란", original_name: "Christopher Nolan", profile_url: null, roles: ["감독"] },
  666277: { id: 2, name: "Celine Song", original_name: null, profile_url: null, roles: ["감독"] },
  693134: { id: 3, name: "Denis Villeneuve", original_name: null, profile_url: null, roles: ["감독"] },
  120467: { id: 4, name: "Wes Anderson", original_name: null, profile_url: null, roles: ["감독"] },
  49047: { id: 5, name: "Alfonso Cuarón", original_name: null, profile_url: null, roles: ["감독"] },
  27205: { id: 1, name: "Christopher Nolan", original_name: null, profile_url: null, roles: ["감독"] },
  329865: { id: 3, name: "Denis Villeneuve", original_name: null, profile_url: null, roles: ["감독"] },
  286217: { id: 6, name: "Ridley Scott", original_name: null, profile_url: null, roles: ["감독"] },
};

// 홈과 상세가 같은 원본을 사용하도록 ID 조회와 누락 처리를 모은다.
export function findMovie(id: number): MovieSummary {
  const movie = MOVIES.find((item) => item.id === id);
  if (!movie) throw new ApiError(404, "MOVIE_NOT_FOUND");
  return movie;
}

// 실제 제공 여부와 국내 개봉 정보는 검증 전까지 예시 또는 빈 값으로 둔다.
export async function getMovieDetail(id: number, options: { mockState?: MockState } = {}): Promise<MovieDetail> {
  const movie = findMovie(id);
  if (options.mockState === "loading") return new Promise(() => {});
  await new Promise((resolve) => setTimeout(resolve, 400));
  if (options.mockState === "error") throw new ApiError(503, "UPSTREAM_UNAVAILABLE");
  const brief = BRIEFS[id];
  return {
    ...movie,
    // 대표 프레임의 표시 문구만 보완하고 공통 목록 원본은 유지한다.
    overview: id === 157336 ? "지구의 생존이 위협받는 가까운 미래, 인류의 새로운 터전을 찾아 우주로 떠나는 탐험가들의 이야기. 시간과 공간을 넘나드는 거대한 여정 속에서 사랑과 생존에 대한 선택이 그려진다." : brief.overview,
    runtime_minutes: brief.runtime_minutes,
    genres: id === 157336 ? [{ id: 878, name: "SF" }, { id: 18, name: "드라마" }] : movie.genre_ids.flatMap((id) => {
      const genre = findGenre(id);
      return genre ? [{ id: genre.id, name: genre.name }] : [];
    }),
    kr_release_date: null,
    certification: id === 157336 ? "12세 관람가" : null,
    directors: [DIRECTORS[id]],
    cast: id === 157336 ? ["매튜 매커너히", "앤 해서웨이", "제시카 차스테인"].map((name, index) => ({ id: 100 + index, name, original_name: null, profile_url: null, roles: ["출연"] })) : [],
    providers: brief.provider_codes.map((code) => ({
      provider_id: PROVIDERS.findIndex((provider) => provider.code === code) + 1,
      code,
      name: PROVIDERS.find((provider) => provider.code === code)!.name,
      logo_url: null,
      types: ["flatrate"],
      subscribed: MOCK_SUBSCRIPTIONS.includes(code),
    })),
    providers_status: brief.provider_codes.length ? "available" : "empty",
    trailer: TRAILER_KEYS[id] ? { site: "YouTube", key: TRAILER_KEYS[id], language: "en", official: true } : null,
    trailer_status: TRAILER_KEYS[id] ? "available" : "empty",
    release_status: "empty",
  };
}

// 장르가 겹치는 기존 영화만 보여 주고 현재 작품은 제외한다.
export async function getSimilar(id: number): Promise<MovieSummary[]> {
  const movie = findMovie(id);
  await new Promise((resolve) => setTimeout(resolve, 400));
  return MOVIES.filter((item) => item.id !== id && item.genre_ids.some((genre) => movie.genre_ids.includes(genre)));
}
