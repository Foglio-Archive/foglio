import { Suspense } from "react";

import { ArchiveView } from "@/components/archive/ArchiveView";

// WF-12. 화면이 주소의 mock_state를 읽으므로 Suspense 안에 둔다.
export default function ArchivePage() {
  return (
    <Suspense fallback={null}>
      <ArchiveView />
    </Suspense>
  );
}
