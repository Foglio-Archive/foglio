import { Suspense } from "react";

import { MypageSidebar } from "@/components/layout/MypageSidebar";

export default function MypageLayout({ children }: LayoutProps<"/mypage">) {
  return (
    // 모바일에서는 사이드바 아래에 본문을 배치해 두 영역의 최소 너비가 겹치지 않게 한다.
    <div className="flex flex-1 flex-col gap-8 lg:flex-row lg:gap-16">
      <Suspense fallback={<div className="w-full shrink-0 lg:w-72" />}>
        <MypageSidebar />
      </Suspense>
      <div className="flex min-w-0 flex-1 flex-col">{children}</div>
    </div>
  );
}
