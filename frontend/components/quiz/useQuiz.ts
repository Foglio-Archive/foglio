"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { answerQuiz, createQuiz, deleteQuiz, getQuizResult, type QuizSource } from "@/lib/api/quiz";
import { ApiError } from "@/lib/api/errors";
import type { AnswerFeedback, QuizMode, QuizResult, QuizSession } from "@/lib/types/quiz";

type Operation = "create" | "answer" | "result" | "delete";
export type QuizFailure = { message: string; restart: boolean; expired: boolean };

// 오류 원인별 복구 동작을 나누고 서버 내부 오류 원문은 화면에 노출하지 않는다.
function describe(error: unknown): QuizFailure {
  if (error instanceof ApiError) {
    if (error.status === 410) return { message: "게임 시간이 만료되었어요. 새 게임을 시작해 주세요.", restart: true, expired: true };
    if (error.code === "ALREADY_ANSWERED") return { message: "이미 제출한 문제예요. 답을 바꿀 수 없어 새 게임이 필요해요.", restart: true, expired: false };
    if (error.code === "QUIZ_OUT_OF_ORDER") return { message: "문제 순서가 현재 게임과 맞지 않아요. 새 게임을 시작해 주세요.", restart: true, expired: false };
    if (error.code === "QUIZ_NOT_COMPLETE") return { message: "아직 제출되지 않은 답이 있어요. 결과를 다시 확인하거나 새 게임을 시작해 주세요.", restart: true, expired: false };
    if (error.status === 429) return { message: "게임은 1분에 3번까지 만들 수 있어요. 잠시 후 다시 시도해 주세요.", restart: false, expired: false };
    if (error.status === 401) return { message: "로그인이 필요해요. 로그인 후 새 게임을 시작해 주세요.", restart: true, expired: false };
    // 502는 장르의 검증된 사실이 부족하거나 AI 생성이 재시도 뒤에도 실패한 경우다(FGL-10-B 19절). 연결 문제가 아니므로 다른 장르를 권한다.
    if (error.status === 502) return { message: "지금은 이 조건으로 문제를 만들지 못했어요. 다른 장르를 고르거나 잠시 후 다시 시도해 주세요.", restart: false, expired: false };
    if (error.status === 503) return { message: "지금은 문제를 불러오거나 채점할 수 없어요. 잠시 후 다시 시도해 주세요.", restart: false, expired: false };
  }
  return { message: "요청을 마치지 못했어요. 연결을 확인한 뒤 다시 시도해 주세요.", restart: false, expired: false };
}

// 현재 문제와 제출 잠금을 한 곳에서 관리해 중복 제출과 순서 건너뛰기를 막는다.
export function useQuiz(source: QuizSource) {
  const [session, setSession] = useState<QuizSession | null>(null);
  const [number, setNumber] = useState(1);
  const [selected, setSelected] = useState<string | null>(null);
  const [feedback, setFeedback] = useState<AnswerFeedback | null>(null);
  const [result, setResult] = useState<QuizResult | null>(null);
  const [busy, setBusy] = useState<Operation | null>(null);
  const [failure, setFailure] = useState<QuizFailure | null>(null);
  const [retryAt, setRetryAt] = useState(0);
  const [remaining, setRemaining] = useState(0);
  const [interrupted, setInterrupted] = useState(false);
  const locked = useRef(false);
  const mounted = useRef(false);
  const current = useRef<QuizSession | null>(null);
  const generation = useRef(0);
  const mode = useRef<{ mode: QuizMode; genreId?: number }>({ mode: "all" });
  const operation = useRef<Operation>("create");

  useEffect(() => {
    mounted.current = true;
    // 새로고침 뒤 정답이나 세션을 복원하지 않고 새 게임 안내만 남긴다.
    const timer = setTimeout(() => setInterrupted(sessionStorage.getItem("quiz-in-progress") === "1"), 0);
    return () => { mounted.current = false; clearTimeout(timer); };
  }, []);

  useEffect(() => {
    if (!retryAt) return;
    const update = () => setRemaining(Math.max(0, Math.ceil((retryAt - Date.now()) / 1000)));
    const timer = setInterval(update, 250);
    update();
    return () => clearInterval(timer);
  }, [retryAt]);

  useEffect(() => {
    if (!session || result || failure?.expired) return;
    const timer = setTimeout(() => setFailure(describe(new ApiError(410, "QUIZ_EXPIRED"))), Math.max(0, Date.parse(session.expires_at) - Date.now()));
    return () => clearTimeout(timer);
  }, [session, result, failure?.expired]);

  // 이동과 다시 시작 모두 폐기 성공을 확인한 뒤에만 현재 세션을 비운다.
  const discard = useCallback(async (keepalive = false) => {
    generation.current += 1;
    const item = current.current;
    if (item) {
      try { await deleteQuiz(source, item.session_id, keepalive); }
      catch (error) { if (!(error instanceof ApiError && error.status === 410)) throw error; }
    }
    current.current = null;
    sessionStorage.removeItem("quiz-in-progress");
  }, [source]);

  // 실패해도 선택과 피드백을 보존하며 같은 요청을 재시도할 수 있게 한다.
  async function run(action: Operation, task: () => Promise<void>) {
    if (locked.current || (action === "create" && retryAt > Date.now())) return;
    locked.current = true; operation.current = action; setBusy(action); setFailure(null);
    try { await task(); }
    catch (error) {
      if (mounted.current) {
        setFailure(describe(error));
        if (error instanceof ApiError && error.status === 429) setRetryAt(Date.now() + (error.retryAfter ?? 60) * 1000);
      }
    } finally { locked.current = false; if (mounted.current) setBusy(null); }
  }

  // 생성 중 이동한 경우 늦게 도착한 세션도 즉시 폐기한다.
  async function start(nextMode: QuizMode, genreId?: number) {
    mode.current = { mode: nextMode, genreId };
    await run("create", async () => {
      await discard();
      const requestedGeneration = generation.current;
      const next = await createQuiz(source, nextMode, genreId);
      if (!mounted.current || generation.current !== requestedGeneration) { await deleteQuiz(source, next.session_id, true); return; }
      current.current = next;
      setSession(next); setNumber(1); setSelected(null); setFeedback(null); setResult(null); setInterrupted(false);
      sessionStorage.setItem("quiz-in-progress", "1");
    });
  }

  // 제출은 현재 문항에만 허용하고 재시도 중에도 같은 선택을 유지한다.
  async function submit() {
    const question = session?.questions.find((q) => q.number === number);
    if (!question || !selected || feedback) return;
    await run("answer", async () => {
      const next = await answerQuiz(source, session!.session_id, { question_id: question.id, selected_option_id: selected });
      if (mounted.current) setFeedback(next);
    });
  }

  // 다음 번호와 완료 여부는 서버 피드백을 기준으로 결정한다.
  async function advance() {
    if (!session || !feedback || locked.current) return;
    if (!feedback.completed && feedback.next_question_number !== null) {
      setNumber(feedback.next_question_number); setSelected(null); setFeedback(null); setFailure(null); return;
    }
    await run("result", async () => {
      const next = await getQuizResult(source, session.session_id);
      if (mounted.current) { setResult(next); sessionStorage.removeItem("quiz-in-progress"); }
    });
  }

  // 새 게임 준비로 돌아갈 때 기존 세션부터 정리한다.
  async function reset() {
    await run("delete", async () => {
      await discard();
      if (mounted.current) { setSession(null); setFeedback(null); setResult(null); setSelected(null); setInterrupted(false); }
    });
  }

  // 실패한 단계만 재실행해 답안 중복 생성이나 결과 초기화를 막는다.
  function retry() {
    if (operation.current === "create") return start(mode.current.mode, mode.current.genreId);
    if (operation.current === "answer") return submit();
    if (operation.current === "result") return advance();
    return reset();
  }

  return { session, number, selected, setSelected, feedback, result, busy, failure, remaining, interrupted, start, submit, advance, reset, retry, discard,
    active: !result && (!!session || busy === "create") && !failure?.expired };
}
