import { Suspense } from "react";
import { QuizView } from "@/components/quiz/QuizView";

// 검색 조건은 클라이언트 경계 안에서만 읽는다.
export default function QuizPage() {
  return <Suspense fallback={<p className="py-12 text-ink-muted" role="status">퀴즈 화면 준비 중...</p>}><QuizView /></Suspense>;
}
