"use client";

import { useEffect, useState } from "react";

// 429 Retry-After 동안 버튼을 잠그는 타이머. 남은 초를 1초마다 다시 계산한다.
// 서버 제한이 기준이고 이 타이머는 안내용이므로, 끝나면 다시 요청할 수 있게 풀어 준다.
export function useCooldown() {
  const [until, setUntil] = useState(0);
  const [now, setNow] = useState(0);

  useEffect(() => {
    if (until === 0) return;
    const timer = setInterval(() => {
      const current = Date.now();
      setNow(current);
      if (current >= until) setUntil(0);
    }, 1000);
    return () => clearInterval(timer);
  }, [until]);

  const remaining = until === 0 ? 0 : Math.max(0, Math.ceil((until - now) / 1000));

  function start(seconds: number | null) {
    const current = Date.now();
    setNow(current);
    // Retry-After가 없으면 짧게 60초를 기본으로 둔다(노션 03 로그인 제한 창).
    setUntil(current + (seconds ?? 60) * 1000);
  }

  return { remaining, start };
}
