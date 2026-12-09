const STAR_PATH = "M12 2.5l2.9 6.4 7 .7-5.3 4.7 1.6 6.9L12 17.6l-6.2 3.6 1.6-6.9L2.1 9.6l7-.7z";

// 별 하나를 빈 별, 반 별, 채운 별로 그린다. 채운 별 위층의 너비만 잘라 반 별을 정확히 표현한다.
export function StarShape({ fill, size, glyph = false }: { fill: number; size: number; glyph?: boolean }) {
  // 팝업은 원본 글꼴의 별 모양을 반 칸씩 잘라 같은 입력 범위를 유지한다.
  if (glyph) return (
    <span aria-hidden="true" className="relative inline-block shrink-0 font-sans font-bold" style={{ width: size, height: size * 58 / 48, fontSize: size * 49 / 48, lineHeight: `${size * 58 / 48}px` }}>
      <span>☆</span>
      <span className="absolute inset-y-0 left-0 overflow-hidden" style={{ width: size * Math.max(0, Math.min(1, fill)) }}>★</span>
    </span>
  );
  return (
    <span aria-hidden="true" className="relative inline-block shrink-0" style={{ width: size, height: size }}>
      <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinejoin="round">
        <path d={STAR_PATH} />
      </svg>
      <span className="absolute inset-y-0 left-0 overflow-hidden" style={{ width: `${Math.max(0, Math.min(1, fill)) * 100}%` }}>
        <svg width={size} height={size} viewBox="0 0 24 24" fill="currentColor" stroke="currentColor" strokeWidth="1.6" strokeLinejoin="round">
          <path d={STAR_PATH} />
        </svg>
      </span>
    </span>
  );
}

// 점수(null이면 0)를 별 5개로 표시한다.
export function Stars({ value, size, className = "", glyph = false }: { value: number | null; size: number; className?: string; glyph?: boolean }) {
  return (
    <span className={`inline-flex items-center ${className}`}>
      {[1, 2, 3, 4, 5].map((star) => (
        <StarShape key={star} size={size} glyph={glyph} fill={Math.max(0, Math.min(1, (value ?? 0) - (star - 1)))} />
      ))}
    </span>
  );
}

export function formatRating(value: number) {
  return value.toFixed(1);
}
