"use client";

import { useEffect, useRef } from "react";
import { useRouter } from "next/navigation";

type TraverseEvent = Event & { navigationType: string; destination: { url: string; index: number } };
type Navigation = EventTarget & { currentEntry: { index: number } };
const message = "게임을 나가면 진행 내용이 사라져요. 나가시겠어요?";

// 링크와 뒤로 가기를 실제 이동 직전에 가로채며 패널 버튼은 건드리지 않는다.
export function useQuizNavigation(active: boolean, discard: (keepalive?: boolean) => Promise<void>, onError: (message: string) => void) {
  const router = useRouter();
  const latest = useRef({ active, discard, onError });
  useEffect(() => { latest.current = { active, discard, onError }; }, [active, discard, onError]);

  useEffect(() => {
    let leaving = false;
    let allowTraverse = false;
    const navigation = (window as Window & { navigation?: Navigation }).navigation;
    const leave = async (go: () => void) => {
      if (leaving || !window.confirm(message)) return;
      leaving = true;
      try { await latest.current.discard(); go(); }
      catch { leaving = false; latest.current.onError("게임을 종료하지 못했어요. 연결을 확인한 뒤 다시 나가 주세요."); }
    };
    const click = (event: MouseEvent) => {
      if (!latest.current.active || event.defaultPrevented || event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
      const anchor = (event.target as Element).closest?.("a[href]") as HTMLAnchorElement | null;
      if (!anchor || anchor.download || (anchor.target && anchor.target !== "_self")) return;
      const next = new URL(anchor.href);
      if (!["http:", "https:"].includes(next.protocol) || (next.origin === location.origin && next.pathname === location.pathname)) return;
      event.preventDefault(); event.stopPropagation();
      void leave(() => { if (next.origin === location.origin) router.push(next.pathname + next.search + next.hash); else location.assign(next.href); });
    };
    const traverse = (raw: Event) => {
      const event = raw as TraverseEvent;
      if (!latest.current.active || allowTraverse || event.navigationType !== "traverse" || new URL(event.destination.url).pathname === location.pathname) return;
      const delta = event.destination.index - navigation!.currentEntry.index;
      event.preventDefault();
      void leave(() => { allowTraverse = true; history.go(delta); });
    };
    // Navigation API가 없는 환경에서는 같은 URL의 보호 항목으로 뒤로 가기를 확인한다.
    let guarded = false;
    if (active && !navigation) { history.pushState({ ...history.state, quizGuard: true }, ""); guarded = true; }
    const pop = () => {
      if (!guarded || !latest.current.active || allowTraverse) return;
      void leave(() => { allowTraverse = true; history.go(-2); });
      history.pushState({ ...history.state, quizGuard: true }, "");
    };
    const beforeUnload = (event: BeforeUnloadEvent) => {
      if (latest.current.active && !leaving) { event.preventDefault(); event.returnValue = ""; }
    };
    // 닫기 확인이 취소되면 pagehide가 없으므로 게임도 유지된다.
    const pageHide = () => { if (latest.current.active) void latest.current.discard(true).catch(() => {}); };
    document.addEventListener("click", click, true);
    navigation?.addEventListener("navigate", traverse);
    window.addEventListener("popstate", pop);
    window.addEventListener("beforeunload", beforeUnload);
    window.addEventListener("pagehide", pageHide);
    return () => {
      document.removeEventListener("click", click, true);
      navigation?.removeEventListener("navigate", traverse);
      window.removeEventListener("popstate", pop);
      window.removeEventListener("beforeunload", beforeUnload);
      window.removeEventListener("pagehide", pageHide);
      if (guarded && history.state?.quizGuard) history.back();
    };
  }, [router, active]);
}
