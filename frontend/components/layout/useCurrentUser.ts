"use client";

import { useEffect, useState } from "react";

import { getMe } from "@/lib/api/auth";
import type { User } from "@/lib/types/auth";

// 개인 설정에서 저장하면 이 이벤트(detail: 저장된 User)로 헤더·사이드바 표시를 새로고침 없이 바꾼다.
export const USER_UPDATED_EVENT = "foglio:user-updated";

// 로그인 사용자를 /api/me에서 읽는다. 실패하면 null로 둔다(가짜 이름을 보이지 않게).
export function useCurrentUser(): User | null {
  const [user, setUser] = useState<User | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    getMe(controller.signal)
      .then(setUser)
      .catch(() => undefined);
    const onUpdated = (event: Event) => setUser((event as CustomEvent<User>).detail);
    window.addEventListener(USER_UPDATED_EVENT, onUpdated);
    return () => {
      controller.abort();
      window.removeEventListener(USER_UPDATED_EVENT, onUpdated);
    };
  }, []);

  return user;
}
