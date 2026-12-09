"use client";

import Image from "next/image";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useRef, useState } from "react";

import { ArrowButton, PopularCarousel } from "@/components/home/PopularCarousel";
import { MovieCard, PosterRow, yearAndRating } from "@/components/home/PosterRow";
import { ProviderLogo } from "@/components/home/ProviderLogo";
import { SectionShell } from "@/components/home/SectionShell";
import { useHomeSection } from "@/components/home/useHomeSection";
import { Button } from "@/components/ui/Button";
import { Modal } from "@/components/ui/Modal";
import { MOCK_SUBSCRIPTIONS, type MockState } from "@/lib/api/mock/home";
import { GENRES } from "@/lib/design/genres";
import { PROVIDERS } from "@/lib/design/providers";
import type { ProviderCode } from "@/lib/types/auth";
import type { SectionPage } from "@/lib/types/movie";
import styles from "./Home.module.css";

// 응답이 비어 있으면 API가 준 상태와 관계없이 빈 목록으로 표시한다.
function statusOf(section: { data: SectionPage | null; loading: boolean; failed: boolean }) {
  if (section.loading) return "loading" as const;
  if (section.failed || !section.data) return "error" as const;
  return section.data.items.length === 0 ? ("empty" as const) : ("ready" as const);
}

// 날짜 경계에서 하루 차이가 나지 않도록 KST 날짜끼리 비교한다.
function dDay(date: string | null | undefined) {
  if (!date) return "개봉일 미정";
  const today = new Date(Date.now() + 9 * 3600_000).toISOString().slice(0, 10);
  const days = Math.round((Date.parse(date) - Date.parse(today)) / 86_400_000);
  const label = days === 0 ? "D-DAY" : days > 0 ? `D-${days}` : "";
  return [date.replaceAll("-", "."), label].filter(Boolean).join(" | ");
}

// 구독 수정은 확인할 때만 필터에 반영하고 취소하면 기존 선택을 유지한다.
function SubscriptionPicker({ open, value, onClose, onSave }: { open: boolean; value: ProviderCode[]; onClose: () => void; onSave: (codes: ProviderCode[]) => void }) {
  const [draft, setDraft] = useState(value);
  return <Modal open={open} title="내 OTT 구독 관리" onClose={onClose} actions={<>
    <Button variant="secondary" onClick={onClose}>취소</Button>
    <Button onClick={() => onSave(draft)}>적용</Button>
  </>}>
    <p className="mb-4 text-sm">구독 중인 서비스를 선택해 주세요.</p>
    <div className="flex flex-wrap gap-3">{PROVIDERS.map((provider) => <button key={provider.code} type="button" aria-pressed={draft.includes(provider.code)} className={styles.chip} onClick={() => setDraft((codes) => codes.includes(provider.code) ? codes.filter((code) => code !== provider.code) : [...codes, provider.code])}>
      <ProviderLogo code={provider.code} label />
    </button>)}</div>
    <p className="mt-4 text-sm">이 화면의 예시 설정이며 새로고침하면 초기화됩니다.</p>
  </Modal>;
}

// 검색 매개변수로 기존 상태 검증을 유지하고 각 섹션은 독립적으로 불러온다.
export function HomeSections() {
  const mockState = (useSearchParams().get("mock_state") ?? undefined) as MockState | undefined;
  const [period, setPeriod] = useState<"day" | "week">("day");
  const [ott, setOtt] = useState<ProviderCode | "all">("all");
  const [subscriptions, setSubscriptions] = useState(MOCK_SUBSCRIPTIONS);
  const [pickerOpen, setPickerOpen] = useState(false);
  const [rankingPage, setRankingPage] = useState(0);
  const rankingRef = useRef<HTMLOListElement>(null);
  const popular = useHomeSection("popular", { mockState });
  const myOtt = useHomeSection("my_ott", { providerCodes: ott === "all" ? subscriptions : [ott], mockState });
  const trending = useHomeSection("trending", { period, mockState });
  const taste = useHomeSection("taste", { mockState });
  const nowPlaying = useHomeSection("now_playing", { mockState });
  const upcoming = useHomeSection("upcoming", { mockState });
  const classics = useHomeSection("classics", { mockState });
  const movies = popular.data?.items ?? [];

  // 순위 목록의 스크롤과 버튼 상태를 함께 바꿔 다섯 작품 단위로 이동한다.
  function moveRanking(next: number) {
    setRankingPage(next);
    rankingRef.current?.scrollTo({ left: next * 1430, behavior: "smooth" });
  }

  return <div className={styles.home}>
    <SectionShell id="popular" level={1} title="THE CINEMA EDIT." status={statusOf(popular)} onRetry={popular.retry}>
      {popular.data && <PopularCarousel items={popular.data.items} />}
    </SectionShell>
    <SectionShell id="my-ott" title="내 OTT에서 만나는 영화" status={statusOf(myOtt)} onRetry={myOtt.retry} emptyMessage={subscriptions.length ? "선택한 OTT에서 볼 수 있는 영화가 없어요." : "구독 중인 OTT를 추가해 주세요."} actions={
      <div className={styles.filters} aria-label="OTT 필터">
        <button type="button" aria-pressed={ott === "all"} className={`${styles.chip} ${styles.allChip}`} onClick={() => setOtt("all")}>전체</button>
        {PROVIDERS.filter((provider) => subscriptions.includes(provider.code)).map((provider) => <button key={provider.code} type="button" aria-label={provider.name} aria-pressed={ott === provider.code} data-code={provider.code} onClick={() => setOtt(provider.code)} className={`${styles.chip} ${styles.brandChip}`}><ProviderLogo code={provider.code} label /></button>)}
        <button type="button" aria-label="OTT 구독 추가" onClick={() => setPickerOpen(true)} className={`${styles.chip} ${styles.plus}`}>+</button>
      </div>
    }>{myOtt.data && <PosterRow items={myOtt.data.items} caption={yearAndRating} />}</SectionShell>
    {pickerOpen && <SubscriptionPicker open value={subscriptions} onClose={() => setPickerOpen(false)} onSave={(codes) => { setSubscriptions(codes); if (ott !== "all" && !codes.includes(ott)) setOtt("all"); setPickerOpen(false); }} />}
    <SectionShell id="trending" eyebrow="TRENDING NOW" title="지금 주목받는 영화 TOP 10" description={period === "day" ? "TMDB의 인기 지표로 만나는 오늘의 영화" : "TMDB의 인기 지표로 만나는 이번 주의 영화"} status={statusOf(trending)} onRetry={trending.retry} actions={
      <div className={styles.tabs}>{(["day", "week"] as const).map((value) => <button key={value} type="button" className={styles.tab} aria-pressed={period === value} onClick={() => { setPeriod(value); moveRanking(0); }}>{value === "day" ? "오늘" : "이번 주"}</button>)}</div>
    }>{trending.data && <div className={styles.ranking}>
      <ol ref={rankingRef} className={styles.row} onScroll={(event) => setRankingPage(event.currentTarget.scrollLeft > 700 ? 1 : 0)}>{trending.data.items.map((item) => <li key={item.id} className={styles.ranked}><span className={styles.rank}>{String(item.rank).padStart(2, "0")}</span><MovieCard item={item} caption={yearAndRating(item)} /></li>)}</ol>
      <ArrowButton ranking direction="prev" disabled={rankingPage === 0} onClick={() => moveRanking(0)} />
      <ArrowButton ranking direction="next" disabled={rankingPage === 1 || trending.data.items.length <= 5} onClick={() => moveRanking(1)} />
    </div>}</SectionShell>
    <SectionShell id="taste" eyebrow="FOR YOUR TASTE" title="당신의 취향을 담은 영화" description="선호 장르와 나의 관람 기록을 바탕으로 추천해요" moreHref="/discover/taste" status={statusOf(taste)} onRetry={taste.retry} emptyMessage="선호 장르를 고르면 취향에 맞는 영화를 추천해 드려요.">
      {taste.data && <PosterRow items={taste.data.items} caption={(item) => item.reason ?? yearAndRating(item)} />}
    </SectionShell>
    <SectionShell id="now-playing" eyebrow="NOW PLAYING" title="현재 상영 중인 영화" description="국내 극장 상영작, API 연동 후 최신 목록 표시" moreHref="/discover/now-playing" status={statusOf(nowPlaying)} onRetry={nowPlaying.retry}>
      {nowPlaying.data && <PosterRow items={nowPlaying.data.items} caption={yearAndRating} />}
    </SectionShell>
    <SectionShell id="upcoming" eyebrow="COMING SOON" title="개봉을 기다리는 영화" description="국내 개봉 예정작, 날짜와 D-DAY 표시" moreHref="/discover/upcoming" status={statusOf(upcoming)} onRetry={upcoming.retry}>
      {upcoming.data && <PosterRow items={upcoming.data.items} caption={(item) => dDay(item.kr_release_date)} />}
    </SectionShell>
    <SectionShell id="artists" eyebrow="FAVORITE ARTISTS" title="좋아하는 아티스트의 작품" description="좋아하는 감독과 배우의 필모그래피" moreHref="/discover/artists" status={statusOf(popular)} onRetry={popular.retry}>
      <ul className={styles.artists}>{ARTISTS.map((artist) => {
        const movie = movies.find((item) => item.id === artist.movieId);
        return <li key={artist.id} className={styles.artistPair}><div className={styles.artistProfile}><Link href={`/people/${artist.id}`}><Image src={`/images/home/${artist.image}.png`} width={170} height={218} alt={artist.name} className={styles.artistImage} /><p className={styles.artistName}>{artist.name}</p><p className={styles.artistCaption}>감독, 필모그래피</p></Link></div>{movie && <MovieCard item={movie} caption="대표 작품" />}</li>;
      })}</ul>
    </SectionShell>
    <SectionShell id="genres" eyebrow="EXPLORE BY GENRE" title="장르별 영화 탐색" description="19개 장르, 가로 스크롤로 더 많은 장르 탐색" moreHref="/discover/genres" status="ready">
      <ul className={styles.row}>{HOME_GENRES.map((genre, index) => <li key={genre.id}><Link href={`/discover/genres/${genre.id}`} className={styles.genreCard} style={{ background: `linear-gradient(150deg, ${genre.donutColor}, var(--color-ink))` }}>
        {movies[index % movies.length]?.poster_path && <Image src={`https://image.tmdb.org/t/p/w500${movies[index % movies.length].poster_path}`} alt="" fill sizes="218px" className="object-cover" />}
        <span className={styles.genreTitle}>{genre.id === 878 ? "SF" : genre.id === 10770 ? "TV 영화" : genre.name}</span>
      </Link></li>)}</ul>
    </SectionShell>
    <SectionShell id="classics" eyebrow="HIDDEN MASTERPIECES" title="아직 만나지 못한 명작" description="높은 평점의 작품 중 아직 기록하지 않은 영화" moreHref="/discover/classics" status={statusOf(classics)} onRetry={classics.retry}>
      {classics.data && <PosterRow items={classics.data.items} caption={yearAndRating} />}
    </SectionShell>
    <SectionShell id="curation" eyebrow="KINO’S PICKS" title="키노의 영화 큐레이션" description="테마별로 만나는 새로운 영화 컬렉션" moreHref="/discover/curation" status="ready">
      <ul className={styles.curations}>{CURATIONS.map((theme) => {
        const movie = movies.find((item) => item.id === theme.movieId);
        return <li key={theme.id}><Link href={`/discover/curation/${theme.id}`}><div className={`${styles.curationImage} bg-accent-soft`}>{movie?.poster_path && <Image src={`https://image.tmdb.org/t/p/w500${movie.poster_path}`} alt="" fill sizes="(max-width: 1023px) 100vw, 448px" />}</div><p className={styles.curationTitle}>{theme.title}</p><p className={styles.curationCaption}>{theme.description}</p></Link></li>;
      })}</ul>
    </SectionShell>
    <footer className={styles.footer}>
      <Image src="/brand/foglio-logo.png" width={150} height={68} alt="Foglio" className={styles.footerLogo} />
      <p className={styles.footerTagline}>영화를 발견하고, 기록하고, 취향을 쌓아가는 곳.</p>
      <p className={styles.credits}>영화 데이터: TMDB, OTT 제공 정보: JustWatch</p>
      <p className={styles.fixtureNote}>와이어프레임 예시 데이터, 실제 목록은 API 연동 후 갱신</p>
    </footer>
  </div>;
}

const ARTISTS = [
  { id: 525, name: "크리스토퍼 놀란", image: "christopher-nolan", movieId: 157336 },
  { id: 2518227, name: "셀린 송", image: "celine-song", movieId: 666277 },
  { id: 137427, name: "드니 빌뇌브", image: "denis-villeneuve", movieId: 693134 },
];
const CURATIONS = [
  { id: "lingering", title: "여운이 오래 남는 영화", description: "인연과 선택에 관한 이야기", movieId: 666277 },
  { id: "space", title: "우주로 떠나는 영화", description: "미지의 세계를 탐험하는 SF", movieId: 49047 },
  { id: "visual", title: "영상미에 빠져드는 순간", description: "화면 속 풍경이 기억에 남는 작품", movieId: 693134 },
];

// 시안에서 먼저 보이는 장르 순서를 보존하고 나머지 항목도 같은 목록에서 탐색한다.
const GENRE_ORDER = [878, 10749, 12, 35, 53, 18, 28, 16, 80, 99, 10751, 14, 36, 27, 10402, 9648, 10770, 10752, 37];
const HOME_GENRES = GENRE_ORDER.flatMap((id) => GENRES.filter((genre) => genre.id === id));
