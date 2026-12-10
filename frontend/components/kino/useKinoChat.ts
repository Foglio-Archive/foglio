"use client";

import { useCallback, useEffect, useRef, useState } from "react";

import { streamKino } from "@/lib/api/kino";
import { KinoStreamError } from "@/lib/api/kino-stream";
import { SESSION_CLEARED_EVENT } from "@/lib/api/session-events";
import type { KinoMessage, KinoRecommendation } from "@/lib/types/kino";

export type KinoTurn = {
  id: number;
  prompt: string;
  text: string;
  items: KinoRecommendation[];
  status: "streaming" | "done" | "cancelled" | "error";
  error?: { message: string; retryable: boolean };
};

// 완료된 문답만 입력 제한에 맞춰 보내 실패한 답변의 재전송을 막는다.
export function kinoHistory(turns: KinoTurn[], prompt: string): KinoMessage[] {
  const pairs = turns.filter((turn) => turn.status === "done" && turn.text.trim()).map((turn): KinoMessage[] => [
    { role: "user", content: turn.prompt },
    { role: "assistant", content: turn.text.slice(0, 2000) },
  ]);
  while (pairs.length > 9 || pairs.flat().reduce((total, message) => total + message.content.length, prompt.length) > 12000) pairs.shift();
  return [...pairs.flat(), { role: "user", content: prompt }];
}

// 요청별 제어기를 구분해 취소 후 늦게 도착한 응답을 무시한다.
export function useKinoChat() {
  const [open, setOpen] = useState(false);
  const [turns, setTurns] = useState<KinoTurn[]>([]);
  const [draft, setDraft] = useState("");
  const [source, setSource] = useState<"api" | "mock">("api");
  const active = useRef<AbortController | null>(null);
  const sequence = useRef(0);
  const streaming = turns.some((turn) => turn.status === "streaming");

  // 취소하면 중간 본문을 남기고 다음 요청 문맥에서는 제외한다.
  const cancel = useCallback(() => {
    active.current?.abort();
    active.current = null;
    setTurns((current) => current.map((turn) => turn.status === "streaming" ? { ...turn, status: "cancelled" } : turn));
  }, []);

  // 새 대화와 로그아웃은 입력란까지 메모리에서 지운다.
  const reset = useCallback(() => {
    cancel();
    setTurns([]);
    setDraft("");
    setSource("api");
  }, [cancel]);

  useEffect(() => {
    const clearSession = () => { reset(); setOpen(false); };
    window.addEventListener(SESSION_CLEARED_EVENT, clearSession);
    return () => {
      window.removeEventListener(SESSION_CLEARED_EVENT, clearSession);
      active.current?.abort();
    };
  }, [reset]);

  // 재시도는 같은 질문의 답변만 교체하고 중복 요청을 즉시 차단한다.
  async function send(value = draft, retryId?: number) {
    const prompt = value.trim();
    if (!prompt || prompt.length > 2000 || active.current) return;
    const controller = new AbortController();
    active.current = controller;
    const id = ++sequence.current;
    const before = retryId === undefined ? turns : turns.slice(0, turns.findIndex((turn) => turn.id === retryId));
    setDraft("");
    setTurns([...before, { id, prompt, text: "", items: [], status: "streaming" }]);
    const update = (change: (turn: KinoTurn) => KinoTurn) => {
      if (active.current !== controller || controller.signal.aborted) return;
      setTurns((current) => current.map((turn) => turn.id === id ? change(turn) : turn));
    };
    // heartbeat만 계속 오는 경우에도 계약의 전체 생성 기한을 지킨다.
    const deadline = setTimeout(() => {
      update((turn) => ({ ...turn, status: "error", error: { message: "응답 시간이 길어지고 있어. 다시 시도해 줘.", retryable: true } }));
      controller.abort();
      if (active.current === controller) active.current = null;
    }, 90000);
    try {
      await streamKino({ messages: kinoHistory(before, prompt), locale: "ko-KR" }, controller.signal, (event) => {
        if (event.type === "delta") update((turn) => ({ ...turn, text: turn.text + event.text }));
        if (event.type === "movies") update((turn) => ({ ...turn, items: event.items }));
        if (event.type === "done") update((turn) => event.finish_reason === "stop"
          ? { ...turn, status: "done" }
          : { ...turn, status: "error", error: { message: "답변이 끝까지 완성되지 않았어. 다시 시도해 줘.", retryable: true } });
        if (event.type === "error") update((turn) => ({ ...turn, status: "error", error: { message: event.message, retryable: event.retryable } }));
      }, (next) => { if (active.current === controller && !controller.signal.aborted) setSource(next); }, retryId !== undefined);
    } catch (error) {
      if (!controller.signal.aborted) update((turn) => ({ ...turn, status: "error", error: {
        message: error instanceof KinoStreamError ? error.message : "답변을 읽지 못했어. 다시 시도해 줘.",
        retryable: error instanceof KinoStreamError ? error.retryable : true,
      } }));
    } finally {
      clearTimeout(deadline);
      if (active.current === controller) active.current = null;
    }
  }

  // 닫을 때는 기존 대화를 유지하고 진행 중인 생성만 멈춘다.
  function close() { cancel(); setOpen(false); }

  return { open, setOpen, turns, draft, setDraft, source, streaming, send, cancel, reset, close };
}
