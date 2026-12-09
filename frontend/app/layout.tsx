import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "Foglio",
  description: "개인의 영화 취향을 기록하는 AI 기반 OTT 영화 아카이브",
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="ko" className="h-full antialiased">
      <body className="min-h-full flex flex-col">{children}</body>
    </html>
  );
}
