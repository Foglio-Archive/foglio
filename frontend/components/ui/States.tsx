import type { ReactNode } from "react";

import { Button } from "./Button";

// 명세 4.3 공통 상태. 로딩은 실제 내용 자리를 회색 블록으로 먼저 채운다.
export function Skeleton({ className = "" }: { className?: string }) {
  return <div aria-hidden="true" className={`animate-pulse rounded-lg bg-line/60 ${className}`} />;
}

export function EmptyState({ message, action }: { message: string; action?: ReactNode }) {
  return (
    <div className="flex flex-col items-center gap-4 py-12 text-center text-ink-muted">
      <p>{message}</p>
      {action}
    </div>
  );
}

// 오류가 나도 기존 데이터와 입력은 지우지 않고, 다시 시도할 수 있으면 버튼을 보여 준다.
export function ErrorState({ message, onRetry }: { message: string; onRetry?: () => void }) {
  return (
    <div role="alert" className="flex flex-col items-center gap-4 py-12 text-center text-ink-muted">
      <p>{message}</p>
      {onRetry && (
        <Button variant="secondary" onClick={onRetry}>
          다시 시도
        </Button>
      )}
    </div>
  );
}
