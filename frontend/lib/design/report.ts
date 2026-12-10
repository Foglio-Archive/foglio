import type { GenreStat } from "@/lib/types/taste";

export type GenreSlice = { id: number; name: string; count: number; percentage: number; color: string };
const COLORS = ["var(--color-accent)", "var(--color-report-teal)", "var(--color-report-ochre)", "var(--color-report-purple)", "var(--color-report-sage)"];

// 발생 횟수로 정렬하고 6개 이상이면 상위 3개 외의 장르를 기타로 합친다.
export function reportGenres(genres: GenreStat[]): GenreSlice[] {
  const sorted = [...genres].filter((genre) => genre.count > 0).sort((a, b) => b.count - a.count || a.id - b.id);
  const total = sorted.reduce((sum, genre) => sum + genre.count, 0);
  const grouped = sorted.length >= 6 ? [...sorted.slice(0, 3), { id: -1, name: "기타", count: sorted.slice(3).reduce((sum, genre) => sum + genre.count, 0), percentage: 0 }] : sorted;
  return grouped.map((genre, index) => ({ ...genre, percentage: total ? genre.count / total * 100 : 0, color: COLORS[index] }));
}

// 원본 통계를 바꾸지 않고 도넛의 호와 얇은 구분선을 만든다.
export function genreGradient(slices: GenreSlice[]) {
  let offset = 0;
  return `conic-gradient(${slices.map((slice) => {
    const start = offset;
    offset += slice.percentage;
    return `${slice.color} ${start}% ${Math.max(start, offset - (slices.length > 1 ? 0.3 : 0))}%, var(--color-surface) ${offset}%`;
  }).join(", ")})`;
}
