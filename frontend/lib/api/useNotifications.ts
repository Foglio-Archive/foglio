"use client";

import { useCallback, useEffect, useRef, useState } from "react";

import { createNotificationsClient, type NotificationsClient } from "./notifications";
import { isApiError } from "./errors";
import { SESSION_CLEARED_EVENT } from "./session-events";
import type { NotificationPage } from "@/lib/types/notification";

type State = {
  data: NotificationPage | null;
  loading: boolean;
  error: string | null;
  mutationError: string | null;
  pending: string | null;
};

// 인증 실패와 일시적인 조회 실패를 구분해 복구 방법을 안내한다.
function loadError(error: unknown): string {
  if (isApiError(error) && error.status === 401) return "로그인이 필요해요. 다시 로그인해 주세요.";
  return "알림을 불러오지 못했어요. 잠시 후 다시 시도해 주세요.";
}

// 조회와 변경의 경합을 막고 실패한 읽음 처리를 변경 직전 상태로 복원한다.
export function useNotifications(mockScenario: string | null) {
  const [state, setState] = useState<State>({ data: null, loading: true, error: null, mutationError: null, pending: null });
  const stateRef = useRef(state);
  const clientRef = useRef<Promise<NotificationsClient> | null>(null);
  const requestRef = useRef<AbortController | null>(null);
  const versionRef = useRef(0);
  const mountedRef = useRef(false);
  const busyRef = useRef(false);
  // 401이나 로그아웃 뒤에는 자동 재조회를 멈춰 만료된 세션으로 요청을 반복하지 않는다.
  const authBlockedRef = useRef(false);

  // 同기 참조를 먼저 갱신해 같은 프레임의 중복 클릭도 차단한다.
  const update = useCallback((next: State) => {
    stateRef.current = next;
    if (mountedRef.current) setState(next);
  }, []);

  // 새 조회는 이전 요청을 취소하며 페이지 추가 실패 시 기존 목록을 보존한다.
  const load = useCallback(async (append = false) => {
    if (busyRef.current || (append && stateRef.current.loading)) return;
    requestRef.current?.abort();
    const controller = new AbortController();
    requestRef.current = controller;
    const version = ++versionRef.current;
    const previous = stateRef.current;
    const page = append && previous.data ? previous.data.page + 1 : 1;
    update({ ...previous, loading: true, error: null });
    try {
      clientRef.current ??= createNotificationsClient(mockScenario);
      const client = await clientRef.current;
      const data = await client.list(page, controller.signal);
      if (!mountedRef.current || version !== versionRef.current) return;
      const items = append && previous.data
        ? [...previous.data.items, ...data.items.filter((item) => !previous.data!.items.some((old) => old.id === item.id))]
        : data.items;
      authBlockedRef.current = false;
      update({ ...stateRef.current, data: { ...data, items }, loading: false, error: null });
    } catch (error) {
      if (!mountedRef.current || controller.signal.aborted || version !== versionRef.current) return;
      // 인증이 끊기면 이전 목록과 미확인 배지를 지워 다른 세션의 알림이 남지 않게 한다.
      if (isApiError(error) && error.status === 401) {
        authBlockedRef.current = true;
        update({ ...stateRef.current, data: null, loading: false, error: loadError(error) });
        return;
      }
      update({ ...stateRef.current, loading: false, error: loadError(error) });
    }
  }, [mockScenario, update]);

  // 진입, 포커스 복귀, 보이는 창의 60초 주기로 읽음 수를 갱신한다.
  useEffect(() => {
    mountedRef.current = true;
    const refreshVisible = () => {
      if (document.visibilityState === "visible" && !authBlockedRef.current) void load();
    };
    // 로그아웃 즉시 진행 중 조회를 끊고 배지를 비운다.
    const clearSession = () => {
      authBlockedRef.current = true;
      versionRef.current += 1;
      requestRef.current?.abort();
      update({ ...stateRef.current, data: null, loading: false, error: null });
    };
    void load();
    window.addEventListener("focus", refreshVisible);
    document.addEventListener("visibilitychange", refreshVisible);
    window.addEventListener(SESSION_CLEARED_EVENT, clearSession);
    const timer = window.setInterval(refreshVisible, 60_000);
    return () => {
      mountedRef.current = false;
      versionRef.current += 1;
      requestRef.current?.abort();
      window.clearInterval(timer);
      window.removeEventListener("focus", refreshVisible);
      document.removeEventListener("visibilitychange", refreshVisible);
      window.removeEventListener(SESSION_CLEARED_EVENT, clearSession);
    };
  }, [load, update]);

  // 단건과 전체 변경을 직렬화해 롤백이 다른 변경을 덮어쓰지 않도록 한다.
  const markRead = async (id?: string) => {
    const snapshot = stateRef.current;
    if (busyRef.current || !snapshot.data) return;
    const target = snapshot.data.items.find((item) => item.id === id);
    if (id && (!target || target.is_read)) return;
    if (!id && snapshot.data.unread_count === 0) return;
    busyRef.current = true;
    requestRef.current?.abort();
    versionRef.current += 1;
    const readAt = new Date().toISOString();
    const data = { ...snapshot.data,
      unread_count: id ? Math.max(0, snapshot.data.unread_count - 1) : 0,
      items: snapshot.data.items.map((item) => (!id || item.id === id)
        ? { ...item, is_read: true, read_at: item.read_at ?? readAt } : item),
    };
    update({ data, loading: false, error: null, mutationError: null, pending: id ?? "all" });
    try {
      const client = await clientRef.current!;
      if (id) {
        const result = await client.read(id);
        if (mountedRef.current) update({ ...stateRef.current, data: { ...data, items: data.items.map((item) => item.id === id ? result : item) }, pending: null });
      } else {
        const result = await client.readAll();
        if (mountedRef.current) update({ ...stateRef.current, data: { ...data, unread_count: result.unread_count }, pending: null });
      }
    } catch {
      update({ ...snapshot, loading: false, pending: null, mutationError: "읽음 처리에 실패했어요. 이전 상태로 복원했어요. 다시 시도해 주세요." });
    } finally {
      busyRef.current = false;
    }
  };

  return { ...state, refresh: () => load(), loadMore: () => load(true), markRead };
}
