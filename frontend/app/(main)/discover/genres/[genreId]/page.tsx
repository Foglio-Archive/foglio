import { Suspense } from "react";
import { notFound } from "next/navigation";
import { DISCOVER_GENRES } from "@/lib/design/collections";
import { DiscoverView } from "@/components/discover/DiscoverView";

// 알려진 장르만 정적으로 생성하고 잘못된 식별자는 없는 페이지로 처리한다.
export function generateStaticParams() {
  return DISCOVER_GENRES.map((genre) => ({ genreId: String(genre.id) }));
}

export default async function Page({ params }: { params: Promise<{ genreId: string }> }) {
  const { genreId } = await params;
  const genre = DISCOVER_GENRES.find((item) => String(item.id) === genreId);
  if (!genre) notFound();
  return <Suspense><DiscoverView collection={{ genreId: genre.id }} /></Suspense>;
}
