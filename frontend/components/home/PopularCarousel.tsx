"use client";

import Image from "next/image";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";

import { useFitText } from "@/components/archive/useFitText";
import { Poster } from "@/components/movie/Poster";
import { useToast } from "@/components/ui/Toast";
import { getMovieDetail } from "@/lib/api/movies";
import { deleteWatchlist, putWatchlist, recordErrorMessage, refreshOnConflict } from "@/lib/api/records";
import { findGenre } from "@/lib/design/genres";
import type { MovieDetail } from "@/lib/types/movie";
import type { ProviderCode } from "@/lib/types/auth";
import { ProviderLogo } from "./ProviderLogo";
import styles from "./Home.module.css";
import type { SectionItem } from "@/lib/types/movie";

const VISIBLE_PROVIDERS = 3;

// 화살표는 본문 바깥에 두고 비활성 상태를 버튼 자체에 전달한다.
export function ArrowButton({ direction, disabled, onClick, noun = "작품" }: { direction: "prev" | "next"; disabled: boolean; onClick: () => void; noun?: string }) {
  return <button type="button" aria-label={`${direction === "prev" ? "이전" : "다음"} ${noun}`} disabled={disabled} onClick={onClick} className={`${styles.arrow} ${direction === "prev" ? styles.previous : styles.next}`}>
    <Image src={`/icons/home/chevron-${direction === "prev" ? "left" : "right"}.svg`} width={37} height={37} alt="" />
  </button>;
}

// 확장 카드 오른쪽 정보. 상세 정보는 작품을 고를 때마다 따로 불러오고, 이전 작품의 늦은 응답은 버린다(API 설계 4-2).
function ExpandedInfo({ item }: { item: SectionItem }) {
  const show = useToast();
  const [attempt, setAttempt] = useState(0);
  const [brief, setBrief] = useState<{ id: number; data: MovieDetail | null } | null>(null);
  const [bookmarked, setBookmarked] = useState(item.bookmarked);
  const [saving, setSaving] = useState(false);
  const infoRef = useRef<HTMLDivElement>(null);
  const [allProviders, setAllProviders] = useState(false);

  useEffect(() => {
    let active = true;
    getMovieDetail(item.id).then(
      (data) => active && setBrief({ id: item.id, data }),
      () => active && setBrief({ id: item.id, data: null }),
    );
    return () => {
      active = false;
    };
  }, [item.id, attempt]);

  const data = brief?.id === item.id ? brief.data : undefined;
  const genres = item.genre_ids.map((id) => findGenre(id)?.name).filter(Boolean).join(", ");
  const providers = data?.providers ?? [];
  const shown = allProviders ? providers : providers.slice(0, VISIBLE_PROVIDERS);
  // 긴 제목·원제·장르 줄은 칸에 맞게 글자를 줄인다(최소 60%, 그래도 넘치면 말줄임).
  useFitText(infoRef, [item.title, item.original_title, genres, data?.runtime_minutes ?? ""].join("|"));

  return (
    <div ref={infoRef} className={styles.info}>
      <Link href={`/movies/${item.id}`} className="hover:underline">
        <h3 data-fit title={item.title} className={styles.infoTitle}>{item.title}</h3>
      </Link>
      <p data-fit title={`${item.original_title} | ${item.release_year}`} className={styles.original}>
        {item.original_title} | {item.release_year}
      </p>
      <div className={styles.infoDivider} />
      <p data-fit className={styles.genres}>
        {genres}
        {data?.runtime_minutes != null && ` | ${data.runtime_minutes}분`}
      </p>
      <p className={styles.overview}>{data === undefined ? "불러오는 중..." : data === null ? <button type="button" onClick={() => { setBrief(null); setAttempt((value) => value + 1); }}>상세 정보 불러오기 실패, 다시 시도</button> : data.overview || "줄거리 정보가 없어요."}</p>
      <div className={styles.rating}>
        <p className="font-bold">
          ★ {item.rating?.toFixed(1) ?? "-"} <span className="font-bold">({item.vote_count.toLocaleString("ko-KR")})</span>
        </p>
        {/* 북마크는 카드 확장, 상세 이동과 따로 동작한다(명세 WF-04). */}
        <button
          type="button"
          aria-pressed={bookmarked}
          aria-label={item.watched ? "이미 본 영화는 보고 싶은 목록에 담을 수 없어요" : bookmarked ? "보고 싶은 목록에서 빼기" : "보고 싶은 목록에 담기"}
          disabled={saving || item.watched}
          onClick={async () => {
            // 서버가 성공을 응답한 뒤에만 표시를 바꾸고, 실패하면 이전 상태를 그대로 둔다.
            setSaving(true);
            try {
              if (bookmarked) await deleteWatchlist(item.id);
              else await putWatchlist(item.id);
              setBookmarked(!bookmarked);
              show(bookmarked ? "보고 싶은 목록에서 뺐어요." : "보고 싶은 목록에 담았어요.");
            } catch (error) {
              show(recordErrorMessage(error, "보고 싶은 목록을 바꾸지 못했어요."), "error");
              refreshOnConflict(error);
            } finally {
              setSaving(false);
            }
          }}
          className={`${bookmarked ? "text-accent" : "text-ink-muted hover:text-accent"} disabled:cursor-not-allowed disabled:opacity-40`}
        >
          {!bookmarked ? <Image src="/icons/home/bookmark.svg" width={23} height={23} alt="" /> : <svg width="23" height="23" viewBox="0 0 24 24" fill={bookmarked ? "currentColor" : "none"} stroke="currentColor" strokeWidth="2" aria-hidden="true">
            <path d="M6 3h12v18l-6-4-6 4z" />
          </svg>}
        </button>
      </div>
      <p className={styles.providersTitle}>시청 가능한 OTT</p>
      <ul className={styles.providers}>
        {shown.map((provider) => (
          <li key={provider.provider_id} className={`${styles.chip} ${styles.providerChip}`} title={`${provider.name}: ${provider.types.join(", ")}${provider.subscribed ? " (내 구독)" : ""}`}>
            {provider.code ? <ProviderLogo code={provider.code as ProviderCode} /> : provider.logo_url ? <Image src={provider.logo_url} alt={provider.name} width={34} height={21} /> : <span>{provider.name}</span>}
          </li>
        ))}
        {!allProviders && providers.length > VISIBLE_PROVIDERS && (
          <li>
            <button
              type="button"
              aria-label={`OTT ${providers.length - VISIBLE_PROVIDERS}곳 더 보기`}
              onClick={() => setAllProviders(true)}
              className={`${styles.chip} ${styles.plus}`}
            >
              +
            </button>
          </li>
        )}
        {data && providers.length === 0 && <li className="text-sm text-ink-muted">{data.providers_status === "unavailable" ? "OTT 정보를 확인할 수 없어요." : "국내 시청 가능한 OTT 정보가 없어요."}</li>}
      </ul>
    </div>
  );
}

// WF-04 인기 캐러셀 A안. 한 작품만 펼치고(처음에는 첫 작품), 다른 카드를 누르면 그 카드가 펼쳐진다.
// 좌우 화살표는 한 작품씩 옮기며 끝에서는 비활성이다. 자동 재생은 없다.
export function PopularCarousel({ items }: { items: SectionItem[] }) {
  const [active, setActive] = useState(0);
  const cardRefs = useRef<(HTMLLIElement | null)[]>([]);
  const trackRef = useRef<HTMLUListElement>(null);

  // 목록의 가로 위치만 옮겨 작은 화면에서 페이지가 아래로 밀리지 않게 한다.
  useEffect(() => {
    const card = cardRefs.current[active];
    const track = trackRef.current;
    if (!card || !track) return;
    const left = card.offsetLeft;
    const right = left + card.offsetWidth;
    if (left < track.scrollLeft) track.scrollTo({ left, behavior: "smooth" });
    else if (right > track.scrollLeft + track.clientWidth) track.scrollTo({ left: right - track.clientWidth, behavior: "smooth" });
  }, [active]);

  return (
    <div className={styles.carousel}>
      <ul ref={trackRef} className={styles.carouselTrack} aria-label="인기 영화">
        {items.map((item, index) => {
          const expanded = index === active;
          return (
            <li key={item.id} ref={(node) => { cardRefs.current[index] = node; }} className={styles.carouselItem} data-expanded={expanded} data-index={index}>
              {expanded ? (
                <div className={styles.expanded}>
                  <Link href={`/movies/${item.id}`} aria-label={`${item.title} 상세 보기`} className="shrink-0">
                    <Poster title={item.title} posterUrl={item.poster_url} posterPath={item.poster_path} genreIds={item.genre_ids} sizes="(max-width: 1023px) 358px, 290px" className={styles.expandedPoster} />
                  </Link>
                  <ExpandedInfo key={`${item.id}-${item.bookmarked}-${item.watched}`} item={item} />
                </div>
              ) : (
                <>
                  <button type="button" aria-label={`${item.title} 펼치기`} onClick={() => setActive(index)} className={styles.collapsed}>
                    <Poster title={item.title} posterUrl={item.poster_url} posterPath={item.poster_path} genreIds={item.genre_ids} sizes="258px" className={styles.carouselPoster} />
                  </button>
                  <p className={styles.carouselTitle} title={item.title}>{item.title}</p>
                </>
              )}
            </li>
          );
        })}
      </ul>
      <ArrowButton direction="prev" disabled={active === 0} onClick={() => setActive((i) => i - 1)} />
      <ArrowButton direction="next" disabled={active === items.length - 1} onClick={() => setActive((i) => i + 1)} />
    </div>
  );
}
