import Image from "next/image";

import { findGenre } from "@/lib/design/genres";

type Props = {
  title: string;
  posterUrl: string | null;
  posterPath?: string | null;
  genreIds: number[];
  sizes: string;
  className?: string;
  // 칸 비율이 2:3과 크게 다르면 contain으로 포스터 전체를 보여 주고 빈 곳은 흐린 포스터로 채운다.
  fit?: "cover" | "contain";
};

// 포스터가 없으면(API null, mock) 대표 장르 색 위에 제목을 얹은 대체 표지를 그린다(API 설계 3장 "프론트 대체 이미지").
export function Poster({ title, posterUrl, posterPath, genreIds, sizes, className = "", fit = "cover" }: Props) {
  // TMDB 상대 경로를 우선하고 기존 API의 완성 주소도 계속 지원한다.
  const src = posterPath ? `https://image.tmdb.org/t/p/w500${posterPath}` : posterUrl;
  if (src) {
    return (
      <div className={`relative overflow-hidden rounded-lg bg-line ${className}`}>
        {fit === "contain" && <Image src={src} alt="" aria-hidden="true" fill sizes={sizes} className="scale-110 object-cover opacity-70 blur-xl" />}
        <Image src={src} alt={`${title} 포스터`} fill sizes={sizes} className={fit === "contain" ? "object-contain" : "object-cover"} />
      </div>
    );
  }
  const color = findGenre(genreIds[0] ?? 0)?.donutColor ?? "#716a65";
  return (
    <div
      role="img"
      aria-label={`${title} 포스터 없음`}
      className={`flex items-end overflow-hidden rounded-lg p-4 ${className}`}
      style={{ background: `linear-gradient(160deg, ${color}, #211d1b)` }}
    >
      <span className="text-lg leading-snug font-bold break-keep text-white/90">{title}</span>
    </div>
  );
}
