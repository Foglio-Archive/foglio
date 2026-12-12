"use client";

import Image from "next/image";
import { useRef } from "react";

import { Poster } from "@/components/movie/Poster";
import { RatingStamp } from "@/components/rating/RatingStamp";
import { ticketPaperFor, type TicketPaper } from "@/lib/design/genres";
import type { WatchedItem } from "@/lib/types/archive";

import { useFitText } from "./useFitText";
import styles from "./Archive.module.css";

const PAPER_CLASS: Record<TicketPaper | "default", string> = {
  default: "bg-ticket-default",
  cream: "bg-ticket-cream",
  rose: "bg-ticket-rose",
  blue: "bg-ticket-blue",
  burgundy: "bg-ticket-burgundy",
  gold: "bg-ticket-gold",
  sage: "bg-ticket-sage",
  brown: "bg-ticket-brown",
  charcoal: "bg-ticket-charcoal",
};

// 장르색을 유지하면서 모든 크기에서 같은 절취 모양을 사용한다.
export function paperClass(genreIds: readonly number[]) {
  return PAPER_CLASS[ticketPaperFor(genreIds) ?? "default"];
}

// 티켓 번호마다 일정한 바코드를 만들고 종이 너비에 맞춰 함께 축소한다.
function Barcode({ seed }: { seed: string }) {
  const bars = Array.from({ length: 72 }, (_, index) => ((seed.charCodeAt(index % seed.length) + index * 7) % 3) + 1);
  return (
    <div aria-hidden="true" className={styles.barcode}>
      {bars.map((width, index) => <span key={index} style={{ flex: width }} />)}
    </div>
  );
}

// Figma 원본 좌표를 비율로 공유해 큰 티켓과 컬렉션 티켓의 구성을 일치시킨다.
export function Ticket({ item, compact = false, pressed = false }: { item: WatchedItem; compact?: boolean; pressed?: boolean }) {
  const { movie, record } = item;
  const paper = ticketPaperFor(movie.genre_ids);
  const dark = paper === "charcoal";
  const lightStamp = dark || paper === "burgundy";
  const asset = paper === "blue" || paper === "gold" || paper === "cream" ? `/archive/paper-${paper}.svg` : null;
  // 영문 원어명을 기본으로 쓰고, 원어명이 영문이 아니면(일본어 등) 한글 이름을 쓴다.
  const directors = item.directors.map((person) => (person.original_name && /[A-Za-z]/.test(person.original_name) ? person.original_name : person.name));
  // 칸에는 대표 감독 한 명만, 마우스를 올리면 전체 목록을 보여 준다.
  const fields: [string, string, string][] = [
    ["DATE", record.watched_date?.replaceAll("-", ".") ?? "정보 없음", ""],
    ["RUNTIME", item.runtime_minutes !== null ? `${item.runtime_minutes} MIN` : "정보 없음", ""],
    ["GENRE", item.primary_genre_name_en ?? "정보 없음", ""],
    ["DIRECTOR", directors[0] ?? "정보 없음", directors.join(", ")],
  ];
  const rootRef = useRef<HTMLDivElement>(null);
  useFitText(rootRef, [movie.title, movie.original_title, ...fields.map(([, value]) => value)].join("|"));

  return (
    <div ref={rootRef} className={`${styles.ticket} ${dark ? "text-paper" : "text-ink"}`}>
      <div aria-hidden="true" className={`${styles.ticketPaper} ${asset ? "" : `${styles.tintedPaper} ${paperClass(movie.genre_ids)}`}`}>
        {asset && <Image src={asset} alt="" fill unoptimized />}
      </div>
      <p className={styles.ticketBrand}>FOGLIO<br />CINEMA TICKET</p>
      <p className={styles.ticketNumber}>NO. {record.ticket_number ?? "------"}</p>
      <p data-fit title={movie.title} className={styles.ticketTitle}>{movie.title}</p>
      <p data-fit title={movie.original_title} className={styles.ticketOriginal}>{movie.original_title}</p>
      <dl className={styles.ticketFields}>
        {fields.map(([label, value, full]) => <div key={label}><dt>{label}</dt><dd data-fit title={full || value}>{value}</dd></div>)}
      </dl>
      <div className={styles.ticketPoster}>
        <Poster title={movie.title} posterUrl={movie.poster_url} posterPath={movie.poster_path} genreIds={movie.genre_ids} sizes={compact ? "204px" : "334px"} />
      </div>
      <Image aria-hidden="true" src="/archive/divider.svg" width={447} height={2} alt="" className={styles.divider} />
      <Image aria-hidden="true" src="/archive/divider-short.svg" width={233} height={2} alt="" className={`${styles.divider} ${styles.shortDivider}`} />
      <Image aria-hidden="true" src="/archive/divider-vertical.svg" width={2} height={88} alt="" className={`${styles.divider} ${styles.verticalDivider}`} />
      <Barcode seed={record.ticket_number || String(movie.id)} />
      {record.personal_rating !== null && (
        <RatingStamp key={`${record.personal_rating}`} value={record.personal_rating} light={lightStamp} className={`${styles.ticketStamp} ${pressed ? "motion-safe:animate-stamp-press" : ""}`} />
      )}
    </div>
  );
}
