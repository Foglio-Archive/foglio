import { Suspense } from "react";

import { MypageSidebar } from "@/components/layout/MypageSidebar";

export default function MypageLayout({ children }: LayoutProps<"/mypage">) {
  return (
    <div className="flex flex-1 gap-16">
      <Suspense fallback={<div className="w-72 shrink-0" />}>
        <MypageSidebar />
      </Suspense>
      <div className="flex flex-1 flex-col">{children}</div>
    </div>
  );
}
