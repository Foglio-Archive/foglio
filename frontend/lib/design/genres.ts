// Figma 명세 2.1.2(도넛 19색)와 2.1.4(티켓 8색)를 TMDB 장르 ID 하나로 묶은 표.
// 화면마다 장르 색을 따로 정하지 않도록 이 파일만 참조한다.

export type TicketPaper =
  | "cream"
  | "rose"
  | "blue"
  | "burgundy"
  | "gold"
  | "sage"
  | "brown"
  | "charcoal";

export type Genre = {
  id: number;
  name: string;
  donutColor: string;
  ticketPaper: TicketPaper;
};

export const GENRES: readonly Genre[] = [
  { id: 28, name: "액션", donutColor: "#A94332", ticketPaper: "burgundy" },
  { id: 12, name: "모험", donutColor: "#697D39", ticketPaper: "sage" },
  { id: 16, name: "애니메이션", donutColor: "#D29B4C", ticketPaper: "gold" },
  { id: 35, name: "코미디", donutColor: "#D6B64C", ticketPaper: "gold" },
  { id: 80, name: "범죄", donutColor: "#4A475D", ticketPaper: "burgundy" },
  { id: 99, name: "다큐멘터리", donutColor: "#8C9B85", ticketPaper: "sage" },
  { id: 18, name: "드라마", donutColor: "#801D38", ticketPaper: "cream" },
  { id: 10751, name: "가족", donutColor: "#C58F83", ticketPaper: "cream" },
  { id: 14, name: "판타지", donutColor: "#7457A1", ticketPaper: "blue" },
  { id: 36, name: "역사", donutColor: "#8A654D", ticketPaper: "brown" },
  { id: 27, name: "공포", donutColor: "#41434A", ticketPaper: "charcoal" },
  { id: 10402, name: "음악", donutColor: "#AD527D", ticketPaper: "rose" },
  { id: 9648, name: "미스터리", donutColor: "#355D91", ticketPaper: "charcoal" },
  { id: 10749, name: "로맨스", donutColor: "#B87D42", ticketPaper: "rose" },
  // 화면 표시명은 Figma를 따라 "공상과학"으로 쓴다. API 문서와 응답의 장르 이름은 "SF"이므로 화면은 이름 대신 ID로 이 표를 찾는다.
  { id: 878, name: "공상과학", donutColor: "#426D75", ticketPaper: "blue" },
  // 878과 같은 방식: 화면은 Figma의 "텔레비전 영화", API 문서와 응답은 "TV 영화".
  { id: 10770, name: "텔레비전 영화", donutColor: "#688DB0", ticketPaper: "cream" },
  { id: 53, name: "스릴러", donutColor: "#2B8067", ticketPaper: "burgundy" },
  { id: 10752, name: "전쟁", donutColor: "#656345", ticketPaper: "brown" },
  { id: 37, name: "서부", donutColor: "#A66D35", ticketPaper: "brown" },
];

// 도넛 그래프의 "기타" 조각 전용 색. 장르 선택지로는 노출하지 않는다.
export const OTHER_DONUT_COLOR = "#817B8E";

const GENRE_BY_ID = new Map(GENRES.map((genre) => [genre.id, genre]));

export function findGenre(id: number): Genre | undefined {
  return GENRE_BY_ID.get(id);
}

// 대표 장르는 TMDB 장르 배열의 첫 번째 값이다. 정보가 없으면 null을 돌려주고, 화면은 기본 아이보리 종이를 쓴다.
export function ticketPaperFor(genreIds: readonly number[]): TicketPaper | null {
  const first = genreIds[0];
  if (first === undefined) return null;
  return findGenre(first)?.ticketPaper ?? null;
}
