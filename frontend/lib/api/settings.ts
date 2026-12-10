import { apiRequest } from "@/lib/api/client";
import type { AccountSettings, ProviderCode, Settings } from "@/lib/types/auth";

// WF-09 개인 설정 API(노션 03 2.2). 화면 저장은 PUT 한 번으로 프로필, 구독, 장르를 함께 바꾼다.
export function getSettings(signal?: AbortSignal): Promise<Settings> {
  return apiRequest("/api/me/settings", { signal });
}

export type SettingsDraft = {
  nickname: string;
  avatar_id: number;
  provider_codes: ProviderCode[];
  genre_ids: number[];
};

export function saveSettings(draft: SettingsDraft): Promise<AccountSettings> {
  return apiRequest("/api/me/settings", { method: "PUT", body: draft });
}
