"use client";

import Link from "next/link";
import { Children, type ReactNode } from "react";

import { ArrowButton } from "@/components/home/PopularCarousel";
import { Poster } from "@/components/movie/Poster";
import { useScrollRow } from "@/components/ui/useScrollRow";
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

// 홈 가로 줄 공통: 목록만 스크롤해 모바일 문서 전체가 가로로 넘치지 않게 하고, 양옆에 이전/다음 버튼을 둔다.
// 스크롤할 것이 없으면 버튼을 숨기고, 모바일(639px 이하)은 터치 스크롤만 쓴다.
export function ScrollRow({ ordered = false, className = "", listClassName = styles.row, noun = "영화", children }: { ordered?: boolean; className?: string; listClassName?: string; noun?: string; children: ReactNode }) {
  const { ref, measure, move, edge, scrollable } = useScrollRow(Children.count(children));
  const List = ordered ? "ol" : "ul";
  return <div className={`${styles.scrollRow} ${className}`}>
    <List ref={ref} className={listClassName} onScroll={measure}>{children}</List>
    {scrollable && <>
      <ArrowButton direction="prev" noun={noun} disabled={edge.start} onClick={() => move(-1)} />
      <ArrowButton direction="next" noun={noun} disabled={edge.end} onClick={() => move(1)} />
    </>}
  </div>;
}

// 내 OTT 줄은 화살표 없이 둔다(FGL-16 30번 제외 대상).
export function PosterRow({ items, caption, arrows = true }: { items: SectionItem[]; caption: (item: SectionItem) => ReactNode; arrows?: boolean }) {
  const cards = items.map((item) => <li key={item.id}><MovieCard item={item} caption={caption(item)} /></li>);
  return arrows ? <ScrollRow>{cards}</ScrollRow> : <ul className={styles.row}>{cards}</ul>;
}

// 평점이 없는 작품은 연도만 표시한다.
export function yearAndRating(item: SectionItem) {
  const parts = [item.release_year ? String(item.release_year) : null, item.rating !== null ? `★ ${item.rating.toFixed(1)}` : null];
  return parts.filter(Boolean).join(" | ");
}
