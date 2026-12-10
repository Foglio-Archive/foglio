import Link from "next/link";
import type { SectionPage } from "@/lib/types/movie";
import type { ReactNode } from "react";

import { EmptyState, ErrorState, Skeleton } from "@/components/ui/States";
import styles from "./Home.module.css";

type Props = {
  id: string;
  data?: SectionPage | null;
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
export function SectionShell({ data, id, eyebrow, title, description, moreHref, actions, status, emptyMessage = "표시할 영화가 없어요.", emptyAction, onRetry, children, level = 2 }: Props) {
  if (data?.state === "no_preferences" || data?.state === "no_subscriptions") {
    status = "empty";
    emptyMessage = data.state === "no_preferences" ? "선호 장르나 아티스트를 등록하면 추천 작품을 볼 수 있어요." : "필터에 사용할 구독 OTT를 등록해 주세요.";
    emptyAction = <Link href="/mypage/settings">개인 설정하기</Link>;
  }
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
      {/* 홈 행은 상위 몇 편만 보여 주므로 조회 범위 안내는 더보기 목록에서만 보여 준다(Figma 홈에 없는 문구). */}
      {status === "ready" && children}
    </section>
  );
}
