import type { Metadata } from "next";

import { pretendard, vt323 } from "./fonts";
import "./globals.css";

export const metadata: Metadata = {
  title: "Foglio",
  description: "개인의 영화 취향을 기록하는 AI 기반 OTT 영화 아카이브",
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="ko" className={`${pretendard.variable} ${vt323.variable} h-full antialiased`}>
      <body className="min-h-full flex flex-col font-sans">{children}</body>
    </html>
  );
}
