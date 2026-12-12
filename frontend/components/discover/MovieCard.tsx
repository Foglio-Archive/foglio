import Link from "next/link";
import { Poster } from "@/components/movie/Poster";
import type { MovieSummary } from "@/lib/types/movie";
import baseStyles from "@/components/search/Search.module.css";

// 링크와 표지의 접근성은 공유하고 더보기의 추천 이유나 개봉일만 바꿔 표시한다. note는 강조색 셋째 줄(필모그래피의 역할·관람 여부).
export function MovieCard({ movie, classes = baseStyles, meta, note }: { movie: MovieSummary; classes?: Record<string, string>; meta?: string; note?: string }) {
  const text = meta ?? [movie.release_year ? String(movie.release_year) : null, movie.rating !== null ? `★ ${movie.rating.toFixed(1)}` : null].filter(Boolean).join(", ");
  return <Link href={`/movies/${movie.id}`} className={classes.card}>
    <Poster title={movie.title} posterUrl={movie.poster_url} posterPath={movie.poster_path} genreIds={movie.genre_ids} sizes="(max-width: 1023px) 45vw, 232px" className={classes.poster} />
    <p className={classes.cardTitle} title={movie.title}>{movie.title}</p>
    {text && <p className={classes.cardMeta} title={text}>{text}</p>}
    {note && <p className={classes.cardNote}>{note}</p>}
  </Link>;
}
