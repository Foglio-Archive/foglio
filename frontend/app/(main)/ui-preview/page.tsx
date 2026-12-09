import { notFound } from "next/navigation";
import { connection } from "next/server";
import { Suspense } from "react";

import { UiPreview } from "./UiPreview";

// 공통 UI를 눌러 보는 개발 전용 견본 화면. 운영에서는 proxy.ts가 먼저 404로 막고, 여기서 한 번 더 확인한다.
// connection()으로 요청 시점에 환경변수를 읽어, 빌드할 때 값이 굳지 않게 한다.
async function DevOnly() {
  await connection();
  if (process.env.APP_ENV !== "development") notFound();
  return <UiPreview />;
}

export default function UiPreviewPage() {
  return (
    <Suspense>
      <DevOnly />
    </Suspense>
  );
}
