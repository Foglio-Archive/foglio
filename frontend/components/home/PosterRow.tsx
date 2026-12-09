import Link from "next/link";
import type { ReactNode } from "react";

import { Poster } from "@/components/movie/Poster";
import type { SectionItem } from "@/lib/types/movie";
import styles from "./Home.module.css";

// 크기가 다른 홈 목록에서도 포스터와 두 줄 설명의 비율을 유지한다.
export function MovieCard({ item, caption }: { item: SectionItem; caption: ReactNode }) {
  return <div className={styles.movieCard} data-movie-id={item.id}>
    <Link href={`/movies/${item.id}`} className={styles.movieLink}>
      <Poster title={item.title} posterUrl={item.poster_url} posterPath={item.poster_path} genreIds={item.genre_ids} sizes="(max-width: 1023px) 210px, 275px" className={styles.poster} />
      <p className={styles.movieTitle}>{item.title}</p>
      <p className={styles.caption}>{caption}</p>
    </Link>
  </div>;
}

// 목록만 스크롤해 모바일 문서 전체가 가로로 넘치지 않게 한다.
export function PosterRow({ items, caption }: { items: SectionItem[]; caption: (item: SectionItem) => ReactNode }) {
  return <ul className={styles.row}>{items.map((item) => <li key={item.id}><MovieCard item={item} caption={caption(item)} /></li>)}</ul>;
}

// 평점이 없는 작품은 연도만 표시한다.
export function yearAndRating(item: SectionItem) {
  const parts = [item.release_year ? String(item.release_year) : null, item.rating !== null ? `★ ${item.rating.toFixed(1)}` : null];
  return parts.filter(Boolean).join(" | ");
}
