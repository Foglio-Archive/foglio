import Image from "next/image";

import { formatRating, Stars } from "./Stars";
import styles from "./RatingStamp.module.css";

// 원본 이중 링과 비례 글자를 사용해 커서 도장과 티켓 도장의 크기만 다르게 표시한다.
export function RatingStamp({ value, size = 142, light = false, upright = false, className = "" }: { value: number | null; size?: number; light?: boolean; upright?: boolean; className?: string }) {
  return (
    <div role="img" aria-label={value === null ? "별점 도장 없음" : `내 별점 ${formatRating(value)}점 도장`} className={`${styles.stamp} ${value === null ? styles.empty : styles.ink} ${light ? styles.light : ""} ${upright ? styles.upright : ""} ${className}`} style={{ width: size, height: size }}>
      <Image src={value === null ? "/archive/dock-outer.svg" : "/archive/ring-outer.svg"} alt="" fill unoptimized className={styles.outer} />
      <Image src={value === null ? "/archive/dock-inner.svg" : "/archive/ring-inner.svg"} alt="" fill unoptimized className={styles.inner} />
      {value === null ? <><span className={styles.cinema}>CINEMA</span><span className={styles.emptyLabel}>STAMP</span></> : <>
        <span className={styles.label}>CINEMA RATING</span>
        <span className={styles.value}>{formatRating(value)}</span>
        <div className={styles.stars}><Stars value={value} size={17} glyph /></div>
      </>}
    </div>
  );
}
