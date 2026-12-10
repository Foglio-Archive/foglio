import { Suspense } from "react";
import { PersonView } from "@/components/movie/PersonView";

// 동적 인물 ID 접근은 Suspense 내부에서 처리한다.
async function PersonContent({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return <PersonView key={id} id={/^\d+$/.test(id) ? Number(id) : 0} />;
}

export default function PersonPage(props: { params: Promise<{ id: string }> }) {
  return <Suspense fallback={<p>인물 정보 불러오는 중...</p>}><PersonContent {...props} /></Suspense>;
}
