"use client";

import { useCallback, useEffect, useRef, useState } from "react";

// 가로 스크롤 줄의 이전/다음 버튼 상태와 이동(영화 상세 비슷한 영화, 홈 추천 줄).
// 양 끝에서는 그쪽 버튼을 끄고(순환 없음), 스크롤·창 크기·항목 수가 바뀌면 다시 잰다.
export function useScrollRow(count: number) {
  const node = useRef<HTMLElement | null>(null);
  const [edge, setEdge] = useState({ start: true, end: true });

  const measure = useCallback(() => {
    const element = node.current;
    if (!element) return;
    const start = element.scrollLeft <= 2;
    const end = element.scrollLeft + element.clientWidth >= element.scrollWidth - 2;
    setEdge((prev) => (prev.start === start && prev.end === end ? prev : { start, end }));
  }, []);

  const ref = useCallback((element: HTMLElement | null) => {
    node.current = element;
  }, []);

  useEffect(() => {
    measure();
    window.addEventListener("resize", measure);
    return () => window.removeEventListener("resize", measure);
  }, [measure, count]);

  // 한 화면에 온전히 보이는 항목 수만큼 옮겨 다음 화면이 항목 경계에서 시작하게 한다.
  const move = useCallback((direction: 1 | -1) => {
    const element = node.current;
    if (!element) return;
    const [first, second] = element.children as unknown as HTMLElement[];
    const pitch = second ? second.offsetLeft - first.offsetLeft : 0;
    const step = pitch > 0 ? Math.max(1, Math.floor((element.clientWidth + pitch - first.offsetWidth) / pitch)) * pitch : element.clientWidth;
    element.scrollBy({ left: direction * step, behavior: window.matchMedia("(prefers-reduced-motion: reduce)").matches ? "instant" : "smooth" });
  }, []);

  // 스크롤할 것이 없으면 화살표를 숨긴다.
  return { ref, measure, move, edge, scrollable: !(edge.start && edge.end) };
}
