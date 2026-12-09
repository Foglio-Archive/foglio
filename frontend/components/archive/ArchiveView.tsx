"use client";

import Link from "next/link";
import Image from "next/image";
import { useSearchParams } from "next/navigation";
import { useState } from "react";

import { EmptyState, ErrorState, Skeleton } from "@/components/ui/States";
import type { MockState } from "@/lib/api/mock/home";

import { Ticket } from "./Ticket";
import { useWatched } from "./useWatched";
import styles from "./Archive.module.css";

function readMockState(value: string | null): MockState {
  return value === "loading" || value === "error" || value === "empty" ? value : "normal";
}

// 소장 수는 데이터 그대로 표시하고 같은 버튼으로 컬렉션에 진입한다.
function CollectionButton({ total }: { total: number }) {
  return (
      <Link
        href="/mypage/archive/collection"
        className={styles.collectionLink}
      >
        <span>총</span><strong>{total}</strong><span>장 소장</span>
      </Link>
  );
}

// WF-12 나의 아카이브. 최근 관람순 고정이며 화살표로 한 장씩 넘긴다.
export function ArchiveView() {
  const mockState = readMockState(useSearchParams().get("mock_state"));
  const { data, failed, loading, retry } = useWatched("recent", mockState);
  const [index, setIndex] = useState(0);
  const items = data?.items ?? [];
  // 봤어요 해제로 장수가 줄어도 범위 안의 티켓을 보여 준다.
  const current = Math.min(index, Math.max(0, items.length - 1));
  const item = items[current];

  return (
    <div className={styles.archive}>
      <header className={styles.archiveHeader}>
        <div>
          <h1>나의 영화 아카이브</h1>
          <p>보고, 기록하고, 쌓아가는 나만의 영화 티켓 컬렉션</p>
        </div>
        {data && <CollectionButton total={data.collection_total} />}
      </header>

      {loading ? (
        <div role="status" aria-label="아카이브 불러오는 중" className={styles.archiveState}>
          <Skeleton className="aspect-[940/620] w-full motion-reduce:animate-none" />
        </div>
      ) : failed ? (
        <div className={styles.archiveState}><ErrorState message="관람 기록을 불러오지 못했어요." onRetry={retry} /></div>
      ) : !item ? (
        <div className={`${styles.archiveState} flex flex-col items-center gap-2`}>
          <div aria-hidden="true" className="flex aspect-[2/1] w-full items-center justify-center rounded-xl border-2 border-dashed border-line font-ticket text-2xl tracking-widest text-ink-muted">
            FOGLIO CINEMA TICKET
          </div>
          <EmptyState message="아직 관람 기록이 없어요. 본 영화에 봤어요를 눌러 첫 티켓을 받아 보세요." action={<Link href="/search" className="text-accent underline underline-offset-4">영화 탐색하기</Link>} />
        </div>
      ) : (
        <div className={styles.archiveStage}>
          <div className={styles.stack}>
            {/* 소장한 장수만큼 뒤쪽 종이를 겹쳐 빈 기록과 한 장 기록을 구분한다. */}
            {["gold", "blue", "cream"].slice(0, Math.min(3, items.length - 1)).map((paper) => <div key={paper} aria-hidden="true" className={styles.stackPaper}><div className={styles.layerPaper}><Image src={`/archive/stack-${paper}.svg`} fill alt="" unoptimized /></div></div>)}
            <Link href={`/movies/${item.movie.id}`} aria-label={`${item.movie.title} 상세 보기`} className={styles.frontTicket}>
              <Ticket item={item} />
            </Link>
          </div>
          <nav aria-label="티켓 넘기기" className={styles.pager}>
            <button type="button" disabled={current === 0} onClick={() => setIndex(current - 1)} aria-label="이전 티켓"><Image src="/archive/prev.svg" width={37} height={37} alt="" /></button>
            <p aria-live="polite">{current + 1} / {items.length}</p>
            <button type="button" disabled={current >= items.length - 1} onClick={() => setIndex(current + 1)} aria-label="다음 티켓"><Image src="/archive/next.svg" width={37} height={37} alt="" /></button>
          </nav>
        </div>
      )}
    </div>
  );
}
