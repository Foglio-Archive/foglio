import { Suspense } from "react";

import { ArchiveView } from "@/components/archive/ArchiveView";

// WF-12. 관람 기록은 브라우저에서 불러오므로 정적 셸은 Suspense 경계만 둔다.
export default function ArchivePage() {
  return (
    <Suspense fallback={null}>
      <ArchiveView />
    </Suspense>
  );
}
