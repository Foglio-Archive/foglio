import { Suspense } from "react";
import { notFound } from "next/navigation";
import { CURATIONS } from "@/lib/design/collections";
import { DiscoverView } from "@/components/discover/DiscoverView";

// 홈에서 사용하는 세 테마 식별자만 상세 화면에 연결한다.
export function generateStaticParams() {
  return CURATIONS.map((theme) => ({ themeId: theme.id }));
}

export default async function Page({ params }: { params: Promise<{ themeId: string }> }) {
  const { themeId } = await params;
  if (!CURATIONS.some((theme) => theme.id === themeId)) notFound();
  return <Suspense><DiscoverView collection={{ themeId }} /></Suspense>;
}
