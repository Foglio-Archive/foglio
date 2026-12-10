import { Suspense } from "react";
import { DiscoverView } from "@/components/discover/DiscoverView";

// 주소 기반 조건은 지연 경계 안에서 읽는다.
export default function Page() {
  return <Suspense><DiscoverView collection={{ section: "now-playing" }} /></Suspense>;
}
