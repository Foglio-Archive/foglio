import { Suspense } from "react";

import { SearchView } from "@/components/search/SearchView";

// WF-05 영화 탐색. 검색 조건을 주소에서 읽으므로 Suspense로 감싸 정적 생성 단계와 분리한다.
export default function SearchPage() {
  return (
    <Suspense>
      <SearchView />
    </Suspense>
  );
}
