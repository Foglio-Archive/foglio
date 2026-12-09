import { Suspense } from "react";

import { Header } from "@/components/layout/Header";
import { KiLauncher } from "@/components/layout/KiLauncher";

// 공통 헤더와 키노 버튼이 붙는 서비스 화면. Header는 usePathname을 써서
// 동적 경로(/movies/[id] 등)의 사전 렌더링에서 빌드가 실패하지 않도록 Suspense로 감싼다.
export default function MainLayout({ children }: LayoutProps<"/">) {
  return (
    <>
      <Suspense fallback={<div className="h-24 border-b border-line" />}>
        <Header />
      </Suspense>
      <main className="mx-auto flex w-full max-w-[1920px] flex-1 flex-col px-16">{children}</main>
      <KiLauncher />
    </>
  );
}
