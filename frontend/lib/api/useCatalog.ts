"use client";

import { useEffect, useState } from "react";
import { getGenres, getProviders, type Genre, type Provider } from "./catalog";
import { getSettings } from "./settings";
import type { ProviderCode } from "@/lib/types/auth";

// 저장된 구독과 필터 가능 여부를 교차해 쿠팡플레이 등 제외 대상을 숨긴다.
export function useCatalog() {
  const [attempt, setAttempt] = useState(0);
  const [result, setResult] = useState<{ attempt: number; genres: Genre[]; providers: Provider[]; subscriptions: ProviderCode[]; failed: boolean } | null>(null);
  useEffect(() => {
    let active = true;
    Promise.all([getGenres(), getProviders(), getSettings()]).then(
      ([genres, providers, settings]) => active && setResult({ attempt, genres, providers, subscriptions: settings.provider_codes.filter((code) => providers.some((provider) => provider.code === code && provider.available_for_filter)), failed: false }),
      () => active && setResult({ attempt, genres: [], providers: [], subscriptions: [], failed: true }),
    );
    return () => { active = false; };
  }, [attempt]);
  const current = result?.attempt === attempt ? result : null;
  return { genres: current?.genres ?? [], providers: current?.providers ?? [], subscriptions: current?.subscriptions ?? [], loading: !current, failed: current?.failed ?? false, retry: () => setAttempt((value) => value + 1) };
}
