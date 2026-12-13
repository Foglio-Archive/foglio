import "server-only";

import { GENRES } from "@/lib/design/genres";
import type { AnswerFeedback, PublicQuestion, QuizAnswer, QuizResult, QuizSession } from "@/lib/types/quiz";

type Solution = { index: number; explanation: string; movie: number | null };
type StoredQuiz = { session: QuizSession; solutions: Solution[]; feedback: AnswerFeedback[] };
const sessions = new Map<string, StoredQuiz>();
const titles = ["이제 시작하는 영화 여행", "새내기 관객", "시네마 입문자", "영화 애호가", "시네마 마니아", "시네마 마스터"];
const examples = [
  { category: "감독", text: "인터스텔라를 연출한 감독은 누구인가요?", options: ["크리스토퍼 놀란", "드니 빌뇌브", "스티븐 스필버그", "제임스 카메론"], index: 0, explanation: "인터스텔라(2014)는 크리스토퍼 놀란이 연출한 영화입니다.", movie: 157336 },
  { category: "작품 제목", text: "꿈속의 꿈으로 들어가는 작전을 그린 영화는 무엇인가요?", options: ["메멘토", "테넷", "인셉션", "덩케르크"], index: 2, explanation: "인셉션(2010)은 타인의 꿈에 들어가 생각을 심는 작전을 다룹니다.", movie: 27205 },
  { category: "개봉 연도", text: "영화 타이타닉의 최초 개봉 연도는 언제인가요?", options: ["1995년", "1997년", "1999년", "2001년"], index: 1, explanation: "제임스 카메론 감독의 타이타닉은 1997년에 처음 개봉했습니다.", movie: 597 },
  { category: "배우", text: "영화 라라랜드에서 미아를 연기한 배우는 누구인가요?", options: ["앤 해서웨이", "나탈리 포트만", "에이미 애덤스", "엠마 스톤"], index: 3, explanation: "라라랜드의 미아 역은 엠마 스톤이 맡았습니다.", movie: 313369 },
  { category: "장르", text: "우주 탐사와 과학 기술을 주요 소재로 삼는 영화 장르는 무엇인가요?", options: ["서부", "공상과학", "역사", "음악"], index: 1, explanation: "공상과학(SF)은 과학 기술과 그 가능성을 상상하는 장르입니다.", movie: null },
];

// 본문과 오류 헤더를 실제 응답 형태로 만들어 공통 클라이언트를 검증한다.
function failure(status: number, code: string): Response {
  return Response.json({ error: { code, message: code, fields: {}, request_id: "quiz-fixture" } }, {
    status, headers: { "Cache-Control": "no-store", ...(status === 429 ? { "Retry-After": "3" } : {}) },
  });
}

// 모의 세션은 최대 수와 TTL로 제한하고 정답은 서버 메모리에만 둔다.
function prune(): void {
  for (const [id, item] of sessions) if (Date.parse(item.session.expires_at) <= Date.now()) sessions.delete(id);
  while (sessions.size >= 100) sessions.delete(sessions.keys().next().value!);
}

// 명시적 쿼리가 없는 요청은 차단해 실제 Game API와 혼용하지 않는다.
export async function handleQuizMock(request: Request): Promise<Response> {
  const url = new URL(request.url);
  if (url.searchParams.get("quiz_mock") !== "1") return failure(404, "NOT_FOUND");
  const path = url.pathname.replace("/api/quiz-mock/", "");
  const state = url.searchParams.get("quiz_mock_state");
  const reply = (body: unknown, status = 200) => Response.json(body, { status, headers: { "Cache-Control": "no-store" } });
  if (path === "catalog/genres" && request.method === "GET") return reply(GENRES.map(({ id, name }) => ({ id, name })));

  if (path === "quiz/sessions" && request.method === "POST") {
    if (state === "503") return failure(503, "UPSTREAM_UNAVAILABLE");
    if (state === "429") return failure(429, "RATE_LIMITED");
    const body = await request.json().catch(() => null);
    if (!body || !["all", "genre", "watched"].includes(body.mode) || (body.mode === "genre" && !GENRES.some((genre) => genre.id === body.genre_id))) return failure(422, "VALIDATION_ERROR");
    prune();
    await new Promise((resolve) => setTimeout(resolve, state === "slow" ? 5000 : 450));
    const questions: PublicQuestion[] = examples.map((item, i) => ({
      id: crypto.randomUUID(), number: i + 1, category: item.category,
      text: state === "long" ? item.text.repeat(5) : item.text,
      options: item.options.map((text) => ({ id: crypto.randomUUID(), text: state === "long" ? text.repeat(15) : text })),
    }));
    const session: QuizSession = { session_id: crypto.randomUUID(), expires_at: new Date(Date.now() + 30 * 60_000).toISOString(), questions };
    sessions.set(session.session_id, { session, solutions: examples.map(({ index, explanation, movie }) => ({ index, explanation, movie })), feedback: [] });
    return reply(session, 201);
  }

  const match = /^quiz\/sessions\/([^/]+)(?:\/(answers|result))?$/.exec(path);
  if (!match) return failure(404, "NOT_FOUND");
  const [, id, action] = match;
  if (request.method === "DELETE" && !action) { sessions.delete(id); return new Response(null, { status: 204 }); }
  const item = sessions.get(id);
  if (!item || Date.parse(item.session.expires_at) <= Date.now() || state === "410") return failure(410, "QUIZ_EXPIRED");
  if (action === "answers" && request.method === "POST") {
    if (["ALREADY_ANSWERED", "QUIZ_OUT_OF_ORDER"].includes(state ?? "")) return failure(409, state!);
    if (state === "answer503") return failure(503, "UPSTREAM_UNAVAILABLE");
    const answer = await request.json().catch(() => null) as QuizAnswer | null;
    const question = item.session.questions.find((q) => q.id === answer?.question_id);
    if (!question || !question.options.some((o) => o.id === answer?.selected_option_id)) return failure(422, "VALIDATION_ERROR");
    const prior = item.feedback.find((f) => f.question_id === question.id);
    if (prior) return prior.selected_option_id === answer!.selected_option_id ? reply(prior) : failure(409, "ALREADY_ANSWERED");
    if (question.number !== item.feedback.length + 1) return failure(409, "QUIZ_OUT_OF_ORDER");
    const solution = item.solutions[question.number - 1];
    const feedback: AnswerFeedback = {
      ...answer!, correct_option_id: question.options[solution.index].id,
      is_correct: answer!.selected_option_id === question.options[solution.index].id,
      explanation: solution.explanation, next_question_number: question.number === 5 ? null : question.number + 1, completed: question.number === 5,
    };
    item.feedback.push(feedback);
    return reply(feedback);
  }
  if (action === "result" && request.method === "GET") {
    if (item.feedback.length < 5 || state === "QUIZ_NOT_COMPLETE") return failure(409, "QUIZ_NOT_COMPLETE");
    if (state === "result503") return failure(503, "UPSTREAM_UNAVAILABLE");
    const score = item.feedback.filter((f) => f.is_correct).length;
    const result: QuizResult = { score, total: 5, title: titles[score], review: item.feedback.map((f, i) => ({
      question: item.session.questions[i], selected_option_id: f.selected_option_id, correct_option_id: f.correct_option_id,
      explanation: f.explanation, related_movie_id: item.solutions[i].movie,
    })) };
    return reply(result);
  }
  return failure(405, "METHOD_NOT_ALLOWED");
}
