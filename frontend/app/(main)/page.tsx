import { Suspense } from "react";

import { HomeSections } from "@/components/home/HomeSections";

// WF-04 홈. 섹션 묶음이 주소의 검색 매개변수를 읽으므로 Suspense 안에 둔다.
export default function HomePage() {
  return (
    <Suspense fallback={null}>
      <HomeSections />
    </Suspense>
  );
}
