import type { Metadata } from "next";

import { SettingsView } from "@/components/settings/SettingsView";

export const metadata: Metadata = { title: "개인 설정 | Foglio" };

// WF-09 개인 설정. 데이터는 로그인 사용자 기준이라 화면에서 /api/me, /api/me/settings로 불러온다.
export default function SettingsPage() {
  return <SettingsView />;
}
