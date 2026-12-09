import Link from "next/link";
import type { ReactNode } from "react";

import { EmptyState, ErrorState, Skeleton } from "@/components/ui/States";
import styles from "./Home.module.css";

type Props = {
  id: string;
  eyebrow?: string;
  title: string;
  description?: string;
  moreHref?: string;
  actions?: ReactNode;
  status: "loading" | "error" | "empty" | "ready";
  emptyMessage?: string;
  emptyAction?: ReactNode;
  onRetry?: () => void;
  children?: ReactNode;
  level?: 1 | 2;
};

// 섹션 상태는 따로 유지하고 시안의 제목, 구분선, 본문 간격만 공통으로 맞춘다.
export function SectionShell({ id, eyebrow, title, description, moreHref, actions, status, emptyMessage = "표시할 영화가 없어요.", emptyAction, onRetry, children, level = 2 }: Props) {
  const headingId = `${id}-title`;
  const Heading = level === 1 ? "h1" : "h2";
  const variant = { popular: styles.popular, "my-ott": styles.ott, trending: styles.trending, genres: styles.genreSection, artists: styles.artistSection, curation: styles.curation }[id];
  return (
    <section id={id} aria-labelledby={headingId} className={`${styles.section} ${variant ?? ""}`}>
      <div className={styles.sectionHeader}>
        {eyebrow && <p className={styles.eyebrow}>{eyebrow}</p>}
        <Heading id={headingId} className={styles.heading}>{title}</Heading>
        {description && <p className={styles.description}>{description}</p>}
        {(actions || moreHref) && <div className={styles.actions}>
          {actions}
          {moreHref && <Link href={moreHref} className={styles.more}>더보기 <span aria-hidden="true">›</span></Link>}
        </div>}
      </div>
      {status === "loading" && <div aria-busy="true" aria-label={`${title} 불러오는 중`} className="flex gap-7 overflow-hidden">
        {Array.from({ length: 6 }, (_, i) => <Skeleton key={i} className="h-[294px] w-[210px] shrink-0" />)}
      </div>}
      {status === "error" && <ErrorState message="목록을 불러오지 못했어요. 잠시 뒤 다시 시도해 주세요." onRetry={onRetry} />}
      {status === "empty" && <EmptyState message={emptyMessage} action={emptyAction} />}
      {status === "ready" && children}
    </section>
  );
}
