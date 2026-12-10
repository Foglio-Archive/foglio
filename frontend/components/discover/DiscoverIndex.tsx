"use client";

import { useCatalog } from "@/lib/api/useCatalog";
import { ErrorState, Skeleton } from "@/components/ui/States";
import Image from "next/image";
import Link from "next/link";
import { CURATIONS, DISCOVER_GENRES } from "@/lib/design/collections";
import { DiscoverShell } from "./DiscoverView";
import styles from "./Discover.module.css";

// 장식이 없는 장르는 홈의 장르 색으로 채우고 이름 띠를 유지한다.
export function GenreIndex() {
  const catalog = useCatalog();
  const genres = catalog.genres.map((genre) => ({ ...DISCOVER_GENRES.find((item) => item.id === genre.id), ...genre }));
  return <DiscoverShell title="장르별 영화 탐색" subtitle="원하는 장르를 선택해 작품 목록을 탐색하세요.">
    {catalog.loading && <Skeleton className="h-48" />}
    {catalog.failed && <ErrorState message="장르를 불러오지 못했어요." onRetry={catalog.retry} />}
    <ul className={styles.genres}>{genres.map((genre) => <li key={genre.id}>
      <Link href={`/discover/genres/${genre.id}`} className={styles.genreTile} style={genre.image ? undefined : { background: `linear-gradient(150deg, ${genre.donutColor}, var(--color-ink))` }}>
        {genre.image && <Image src={`/images/discover/${genre.image}`} alt="" fill sizes="(max-width: 1023px) 45vw, 218px" className={styles.artwork} />}
        <span className={styles.genreBand}>{genre.name}</span>
      </Link>
    </li>)}</ul>
  </DiscoverShell>;
}

// 편집용 이미지와 설명은 홈의 세 테마와 같은 식별자를 사용한다.
export function CurationIndex() {
  return <DiscoverShell title="키노의 영화 큐레이션" subtitle="키노가 골라낸 테마별 영화 컬렉션">
    <ul className={styles.curations}>{CURATIONS.map((theme) => <li key={theme.id}>
      <Link href={`/discover/curation/${theme.id}`} className={styles.editorial}>
        <div className={styles.editorialImage}><Image src={`/images/discover/${theme.image}`} alt="" fill sizes="(max-width: 1023px) 100vw, 448px" className={styles.artwork} /></div>
        <h2 className={styles.editorialTitle}>{theme.title}</h2><p className={styles.editorialDescription}>{theme.description}</p>
      </Link>
    </li>)}</ul>
  </DiscoverShell>;
}
