import { Suspense } from "react";

import { CollectionView } from "@/components/archive/CollectionView";

// WF-17. 보기 방식, 정렬, mock 상태를 주소에서 읽으므로 Suspense 안에 둔다.
export default function CollectionPage() {
  return (
    <Suspense fallback={null}>
      <CollectionView />
    </Suspense>
  );
}
