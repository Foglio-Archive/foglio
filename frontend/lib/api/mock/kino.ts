import type { KinoRecommendation, KinoRequest } from "@/lib/types/kino";

const movies: KinoRecommendation[] = [
  { movie: { id: 157336, title: "인터스텔라", original_title: "Interstellar", release_date: "2014-11-05", release_year: 2014, poster_url: "/images/kino-interstellar.png", backdrop_url: null, genre_ids: [878, 18], rating: 4.3, vote_count: 10000, popularity: 42, watched: false, bookmarked: false, personal_rating: null }, providers: [{ provider_id: 8, code: "netflix", name: "넷플릭스", logo_url: null, types: ["flatrate"], subscribed: true }], category: "my_ott", reason: "우주를 소재로 한 SF를 원한 조건에 어울려." },
  { movie: { id: 666277, title: "패스트 라이브즈", original_title: "Past Lives", release_date: "2023-06-02", release_year: 2023, poster_url: "/images/kino-past-lives.png", backdrop_url: null, genre_ids: [18, 10749], rating: 4, vote_count: 1000, popularity: 20, watched: false, bookmarked: false, personal_rating: null }, providers: [{ provider_id: 337, code: "disney_plus", name: "디즈니+", logo_url: null, types: ["flatrate"], subscribed: true }], category: "my_ott", reason: "감성적인 드라마를 찾을 때 어울리는 이야기야." },
  { movie: { id: 693134, title: "듄: 파트 투", original_title: "Dune: Part Two", release_date: "2024-02-28", release_year: 2024, poster_url: "/images/kino-dune.png", backdrop_url: null, genre_ids: [878, 12], rating: 4.2, vote_count: 1000, popularity: 30, watched: false, bookmarked: false, personal_rating: null }, providers: [{ provider_id: 356, code: "wavve", name: "웨이브", logo_url: null, types: ["flatrate"], subscribed: false }], category: "other_ott", reason: "웅장한 SF 세계관을 찾는 조건에 어울려." },
];

// 검증용 예시를 실제 SSE 바이트로 분할해 공통 파서와 취소 경로를 그대로 사용한다.
export function createKinoMock(request: KinoRequest, signal: AbortSignal, retry = false): ReadableStream<Uint8Array> {
  const prompt = request.messages.at(-1)?.content ?? "";
  const fail = prompt.includes("오류 테스트") && !retry;
  const text = "오늘은 이런 영화 어때?\n구독 중인 OTT와 영화 취향을 기준으로 골랐어.";
  const events = [
    `: heartbeat\r\n\r\nevent: start\r\ndata: ${JSON.stringify({ request_id: "kino-mock" })}\r\n\r\n`,
    ...text.match(/.{1,7}|\n/g)!.map((chunk) => `event: delta\r\ndata: ${JSON.stringify({ text: chunk })}\r\n\r\n`),
    fail ? `event: error\r\ndata: ${JSON.stringify({ code: "MOCK_UNAVAILABLE", message: "잠시 후 다시 시도해 줘.", retryable: true })}\r\n\r\n` : `event: movies\r\ndata: ${JSON.stringify({ items: movies })}\r\n\r\nevent: done\r\ndata: {"finish_reason":"stop"}\r\n\r\n`,
  ];
  let timer: ReturnType<typeof setTimeout> | undefined;
  let stopped = false;
  let stop: () => void;
  const cleanup = () => { stopped = true; clearTimeout(timer); signal.removeEventListener("abort", stop); };
  return new ReadableStream({
    start(controller) {
      stop = () => { if (!stopped) { cleanup(); controller.error(signal.reason); } };
      signal.addEventListener("abort", stop, { once: true });
      if (signal.aborted) return stop();
      let index = 0;
      const push = () => {
        if (stopped) return;
        if (index === events.length) { cleanup(); controller.close(); return; }
        const bytes = new TextEncoder().encode(events[index++]);
        // 한글과 줄 구분자도 여러 청크에 걸치도록 나눈다.
        controller.enqueue(bytes.slice(0, 31));
        controller.enqueue(bytes.slice(31));
        timer = setTimeout(push, 260);
      };
      timer = setTimeout(push, 600);
    },
    cancel() { cleanup(); },
  });
}
