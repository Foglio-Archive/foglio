"use client";

import { useEffect, type RefObject } from "react";

const MIN_SCALE = 0.6;

// root 안의 [data-fit] 글자가 칸을 넘으면 넘친 비율만큼 --fit을 줄인다. 최소 60%, 그래도 넘치면 CSS 말줄임에 맡긴다.
function fit(root: HTMLElement) {
  root.querySelectorAll<HTMLElement>("[data-fit]").forEach((node) => {
    node.style.setProperty("--fit", "1");
    const { clientWidth, scrollWidth } = node;
    if (clientWidth === 0 || scrollWidth <= clientWidth) return;
    // 반올림 오차로 마지막 글자가 잘리지 않게 아주 조금 더 줄인다.
    node.style.setProperty("--fit", String(Math.max(MIN_SCALE, (clientWidth / scrollWidth) * 0.98)));
  });
}

// 크기 변화(ResizeObserver)와 웹 글꼴 로드(document.fonts.ready)에 다시 맞춘다. text가 바뀌어도 다시 잰다.
export function useFitText(ref: RefObject<HTMLElement | null>, text: string) {
  useEffect(() => {
    const root = ref.current;
    if (!root) return;
    let active = true;
    fit(root);
    const observer = new ResizeObserver(() => fit(root));
    observer.observe(root);
    document.fonts.ready.then(() => {
      if (active) fit(root);
    });
    return () => {
      active = false;
      observer.disconnect();
    };
  }, [ref, text]);
}
