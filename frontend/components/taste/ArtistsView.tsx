"use client";

import Link from "next/link";
import { useState } from "react";
import { EmptyState, ErrorState, Skeleton } from "@/components/ui/States";
import { tasteErrorMessage } from "@/lib/api/taste";
import type { ArtistRole, ArtistSort } from "@/lib/types/taste";
import { ArtistPortrait, FavoriteArtistButton, RoleBadges } from "./ArtistIdentity";
import { useArtists } from "./useTaste";
import { TasteSelect } from "./TasteSelect";
import styles from "./Taste.module.css";

const ROLES = [{ value: "all", label: "전체" }, { value: "director", label: "감독" }, { value: "actor", label: "배우" }] as const;

// 인원수 필터와 개인 관람작 수를 분리해 실제 즐겨찾기 목록을 보여 준다.
export function ArtistsView() {
  const [role, setRole] = useState<ArtistRole>("all");
  const [sort, setSort] = useState<ArtistSort>("recent");
  const { pages, error, loading, retry, more, reset } = useArtists(role, sort);
  const [knownCounts, setKnownCounts] = useState<{ pages: typeof pages; counts: NonNullable<typeof pages>[number]["counts"] | null }>({ pages: null, counts: null });
  // 탭 전환 중에도 마지막으로 확인한 전체 기준 인원수를 유지한다.
  if (pages && pages !== knownCounts.pages) setKnownCounts({ pages, counts: pages[0].counts });
  const counts = pages?.[0].counts ?? knownCounts.counts;
  const items = pages?.flatMap((page) => page.items) ?? [];
  const last = pages?.[pages.length - 1];
  return <section className={styles.page} aria-labelledby="artists-title">
    <header className={styles.header}><h1 id="artists-title">좋아하는 아티스트</h1><p>좋아하는 감독과 배우의 작품을 모아보세요.</p></header>
    <div className={styles.toolbar}>
      <div className={styles.tabs} role="group" aria-label="아티스트 역할">{ROLES.map((option) => <button type="button" key={option.value} aria-pressed={role === option.value} onClick={() => { setRole(option.value); reset(); }}>{option.label} <span>{counts?.[option.value] ?? "-"}</span></button>)}</div>
      <TasteSelect label="아티스트 정렬" value={sort} options={[{ value: "recent", label: "최근 등록순" }, { value: "name", label: "이름순" }, { value: "watched_count", label: "관람작 많은 순" }]} onChange={(value) => { setSort(value as ArtistSort); reset(); }} />
    </div>
    {loading && !pages ? <div role="status" aria-label="아티스트 불러오는 중" className={styles.artistGrid}>{Array.from({ length: 4 }, (_, index) => <Skeleton key={index} className="h-[432px] motion-reduce:animate-none" />)}</div> : error ? <div className={styles.state}><ErrorState message={tasteErrorMessage(error, "좋아하는 아티스트를 불러오지 못했어요.")} onRetry={retry} /></div> : !items.length ? <div className={styles.state}><EmptyState message={role === "all" ? "아직 좋아하는 아티스트가 없어요." : `좋아하는 ${ROLES.find((option) => option.value === role)?.label}가 없어요.`} action={<Link href="/search" className="text-accent underline">아티스트 찾아보기</Link>} /></div> : <>
      <ul className={styles.artistGrid} aria-busy={loading}>{items.map(({ person, watched_count }) => <li key={person.id} className={styles.artistCard}>
        <Link href={`/people/${person.id}`} className={styles.artistLink}><div className={styles.cardPortrait}><ArtistPortrait name={person.name} url={person.profile_url} sizes="(min-width: 1600px) 220px, (min-width: 640px) 28vw, 42vw" /></div><h2 title={person.original_name ? `${person.name} (${person.original_name})` : person.name}>{person.name}</h2><RoleBadges roles={person.roles} /><p>내가 본 작품 <span>{watched_count}편</span></p></Link>
        <FavoriteArtistButton id={person.id} name={person.name} favorite />
      </li>)}</ul>
      {last?.has_next && <button type="button" className={styles.more} disabled={loading} onClick={more}>{loading ? "불러오는 중..." : "더 보기"}</button>}
    </>}
  </section>;
}
