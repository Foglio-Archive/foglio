import { apiRequest } from "./client";
import type { Genre } from "./catalog";
import type { AnswerFeedback, QuizAnswer, QuizMode, QuizResult, QuizSession } from "@/lib/types/quiz";

export type QuizSource = { mock: boolean; state?: string };

// 명시적 스위치가 있을 때만 격리된 모의 경로를 사용한다.
export function quizPath(source: QuizSource, suffix: string): string {
  if (!source.mock) return `/api/game/quiz/sessions${suffix}`;
  const query = new URLSearchParams({ quiz_mock: "1" });
  if (source.state) query.set("quiz_mock_state", source.state);
  return `/api/quiz-mock/quiz/sessions${suffix}?${query}`;
}

// 장르도 동일한 카탈로그 DTO로 읽고 실제 모드에서는 공개 카탈로그를 호출한다.
export function getQuizGenres(source: QuizSource): Promise<Genre[]> {
  return apiRequest(source.mock ? "/api/quiz-mock/catalog/genres?quiz_mock=1" : "/api/catalog/genres");
}

// 생성과 제출은 공통 클라이언트의 쿠키, 오류, Retry-After 처리를 따른다.
export function createQuiz(source: QuizSource, mode: QuizMode, genreId?: number): Promise<QuizSession> {
  return apiRequest(quizPath(source, ""), { method: "POST", body: { mode, ...(mode === "genre" ? { genre_id: genreId } : {}) } });
}

// 같은 답의 재전송을 허용하는 계약에 맞춰 제출 본문을 그대로 유지한다.
export function answerQuiz(source: QuizSource, id: string, answer: QuizAnswer): Promise<AnswerFeedback> {
  return apiRequest(quizPath(source, `/${encodeURIComponent(id)}/answers`), { method: "POST", body: answer });
}

// 점수와 칭호는 클라이언트에서 추측하지 않고 최종 응답을 사용한다.
export function getQuizResult(source: QuizSource, id: string): Promise<QuizResult> {
  return apiRequest(quizPath(source, `/${encodeURIComponent(id)}/result`));
}

// 페이지 종료 중에도 세션 폐기 요청이 전달되도록 keepalive를 지원한다.
export function deleteQuiz(source: QuizSource, id: string, keepalive = false): Promise<void> {
  return apiRequest(quizPath(source, `/${encodeURIComponent(id)}`), { method: "DELETE", keepalive });
}
