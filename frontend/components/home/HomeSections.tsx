"use client";

import Image from "next/image";
import Link from "next/link";
import { useRef, useState } from "react";

import { ArrowButton, PopularCarousel } from "@/components/home/PopularCarousel";
import { MovieCard, PosterRow, yearAndRating } from "@/components/home/PosterRow";
import { ProviderLogo } from "@/components/home/ProviderLogo";
import { SectionShell } from "@/components/home/SectionShell";
import { useHomeSection } from "@/components/home/useHomeSection";
import { useCatalog } from "@/lib/api/useCatalog";
import { ErrorState } from "@/components/ui/States";
import { GENRES } from "@/lib/design/genres";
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

// 섹션별 요청을 분리해 한 곳의 장애가 다른 목록을 가리지 않게 한다.
export function HomeSections() {
  const catalog = useCatalog();
  const { subscriptions } = catalog;
  const [period, setPeriod] = useState<"day" | "week">("day");
  const [ott, setOtt] = useState<ProviderCode | "all">("all");
  const [rankingPage, setRankingPage] = useState(0);
  const rankingRef = useRef<HTMLOListElement>(null);
  const popular = useHomeSection("popular", {});
  const myOtt = useHomeSection("my_ott", { providerCodes: ott === "all" ? undefined : [ott] });
  const trending = useHomeSection("trending", { period });
  const taste = useHomeSection("taste", {});
  const nowPlaying = useHomeSection("now_playing", {});
  const upcoming = useHomeSection("upcoming", {});
  const classics = useHomeSection("classics", {});
  const artists = useHomeSection("artists");
  const lingering = useHomeSection("curation", { themeId: "lingering" });
  const space = useHomeSection("curation", { themeId: "space" });
  const visual = useHomeSection("curation", { themeId: "visual" });
  const themes = [lingering, space, visual];
  const movies = popular.data?.items ?? [];

  // 순위 목록의 스크롤과 버튼 상태를 함께 바꿔 다섯 작품 단위로 이동한다.
  function moveRanking(next: number) {
    setRankingPage(next);
    rankingRef.current?.scrollTo({ left: next * 1430, behavior: "smooth" });
  }

  return <div className={styles.home}>
    {catalog.failed && <ErrorState message="OTT 필터를 불러오지 못했어요." onRetry={catalog.retry} />}
    <SectionShell id="popular" level={1} title="THE CINEMA EDIT." data={popular.data} status={statusOf(popular)} onRetry={popular.retry}>
      {popular.data && <PopularCarousel items={popular.data.items} />}
    </SectionShell>
    <SectionShell id="my-ott" title="내 OTT에서 만나는 영화" data={myOtt.data} status={statusOf(myOtt)} onRetry={myOtt.retry} emptyMessage={subscriptions.length ? "선택한 OTT에서 볼 수 있는 영화가 없어요." : "구독 중인 OTT를 추가해 주세요."} actions={
      <div className={styles.filters} aria-label="OTT 필터">
        <button type="button" aria-pressed={ott === "all"} className={`${styles.chip} ${styles.allChip}`} onClick={() => setOtt("all")}>전체</button>
        {catalog.providers.filter((provider) => subscriptions.some((code) => code === provider.code)).map((provider) => <button key={provider.code} type="button" aria-label={provider.name} aria-pressed={ott === provider.code} data-code={provider.code} onClick={() => setOtt(provider.code as ProviderCode)} className={`${styles.chip} ${styles.brandChip}`}><ProviderLogo code={provider.code as ProviderCode} label /></button>)}
        <Link aria-label="OTT 구독 추가" href="/mypage/settings" className={`${styles.chip} ${styles.plus}`}>+</Link>
      </div>
    }>{myOtt.data && <PosterRow items={myOtt.data.items} caption={yearAndRating} />}</SectionShell>
    <SectionShell id="trending" eyebrow="TRENDING NOW" title="지금 주목받는 영화 TOP 10" description={period === "day" ? "TMDB의 인기 지표로 만나는 오늘의 영화" : "TMDB의 인기 지표로 만나는 이번 주의 영화"} data={trending.data} status={statusOf(trending)} onRetry={trending.retry} actions={
      <div className={styles.tabs}>{(["day", "week"] as const).map((value) => <button key={value} type="button" className={styles.tab} aria-pressed={period === value} onClick={() => { setPeriod(value); moveRanking(0); }}>{value === "day" ? "오늘" : "이번 주"}</button>)}</div>
    }>{trending.data?.truncated && <p role="status" className={styles.partial}>외부 데이터 일부만 불러와 {trending.data.items.length}편만 보여요. 잠시 뒤 다시 보면 더 나올 수 있어요.</p>}
    {/* TOP 10은 외부 조회가 일부 실패하면 10편보다 적게 온다. 다른 홈 행과 달리 이 경우만 안내한다(UPD-014). */}
    {trending.data && <div className={styles.ranking}>
      <ol ref={rankingRef} className={styles.row} onScroll={(event) => setRankingPage(event.currentTarget.scrollLeft > 700 ? 1 : 0)}>{trending.data.items.map((item) => <li key={item.id} className={styles.ranked}><span className={styles.rank}>{item.rank == null ? "" : String(item.rank).padStart(2, "0")}</span><MovieCard item={item} caption={yearAndRating(item)} /></li>)}</ol>
      <ArrowButton ranking direction="prev" disabled={rankingPage === 0} onClick={() => moveRanking(0)} />
      <ArrowButton ranking direction="next" disabled={rankingPage === 1 || trending.data.items.length <= 5} onClick={() => moveRanking(1)} />
    </div>}</SectionShell>
    <SectionShell id="taste" eyebrow="FOR YOUR TASTE" title="당신의 취향을 담은 영화" description="선호 장르와 나의 관람 기록을 바탕으로 추천해요" moreHref="/discover/taste" data={taste.data} status={statusOf(taste)} onRetry={taste.retry} emptyMessage="선호 장르를 고르면 취향에 맞는 영화를 추천해 드려요.">
      {taste.data && <PosterRow items={taste.data.items} caption={(item) => item.reason ?? yearAndRating(item)} />}
    </SectionShell>
    <SectionShell id="now-playing" eyebrow="NOW PLAYING" title="현재 상영 중인 영화" description="국내 극장에서 상영 중인 최신 영화" moreHref="/discover/now-playing" data={nowPlaying.data} status={statusOf(nowPlaying)} onRetry={nowPlaying.retry}>
      {nowPlaying.data && <PosterRow items={nowPlaying.data.items} caption={yearAndRating} />}
    </SectionShell>
    <SectionShell id="upcoming" eyebrow="COMING SOON" title="개봉을 기다리는 영화" description="국내 개봉 예정작, 날짜와 D-DAY 표시" moreHref="/discover/upcoming" data={upcoming.data} status={statusOf(upcoming)} onRetry={upcoming.retry}>
      {upcoming.data && <PosterRow items={upcoming.data.items} caption={(item) => dDay(item.kr_release_date)} />}
    </SectionShell>
    <SectionShell id="artists" eyebrow="FAVORITE ARTISTS" title="좋아하는 아티스트의 작품" description="좋아하는 감독과 배우의 필모그래피" moreHref="/discover/artists" data={artists.data} status={statusOf(artists)} onRetry={artists.retry}>
      <ul className={styles.artists}>{(artists.data?.items ?? []).map((movie) => {
        const artist = movie.related_artists?.[0];
        return <li key={movie.id} className={styles.artistPair}>{artist && <div className={styles.artistProfile}><Link href={`/people/${artist.id}`}>{artist.profile_url ? <Image src={artist.profile_url} width={170} height={218} alt={artist.name} className={styles.artistImage} /> : <div className={styles.artistImage} />}<p className={styles.artistName}>{artist.name}</p><p className={styles.artistCaption}>{artist.roles.join(", ")}</p></Link></div>}<MovieCard item={movie} caption="대표 작품" /></li>;
      })}</ul>
    </SectionShell>
    <SectionShell id="genres" eyebrow="EXPLORE BY GENRE" title="장르별 영화 탐색" description="19개 장르, 가로 스크롤로 더 많은 장르 탐색" moreHref="/discover/genres" status={catalog.loading ? "loading" : catalog.failed ? "error" : catalog.genres.length ? "ready" : "empty"} onRetry={catalog.retry}>
      <ul className={styles.row}>{HOME_GENRES.filter((genre) => catalog.genres.some((item) => item.id === genre.id)).map((genre, index) => <li key={genre.id}><Link href={`/discover/genres/${genre.id}`} className={styles.genreCard} style={{ background: `linear-gradient(150deg, ${genre.donutColor}, var(--color-ink))` }}>
        {movies[index % movies.length]?.poster_url && <Image src={movies[index % movies.length].poster_url!} alt="" fill sizes="218px" className="object-cover" />}
        <span className={styles.genreTitle}>{genre.id === 878 ? "SF" : genre.id === 10770 ? "TV 영화" : genre.name}</span>
      </Link></li>)}</ul>
    </SectionShell>
    <SectionShell id="classics" eyebrow="HIDDEN MASTERPIECES" title="아직 만나지 못한 명작" description="높은 평점의 작품 중 아직 기록하지 않은 영화" moreHref="/discover/classics" data={classics.data} status={statusOf(classics)} onRetry={classics.retry}>
      {classics.data && <PosterRow items={classics.data.items} caption={yearAndRating} />}
    </SectionShell>
    <SectionShell id="curation" eyebrow="KINO’S PICKS" title="키노의 영화 큐레이션" description="테마별로 만나는 새로운 영화 컬렉션" moreHref="/discover/curation" status="ready">
      <ul className={styles.curations}>{CURATIONS.map((theme, index) => {
        const result = themes[index];
        const movie = result.data?.items[0];
        return <li key={theme.id}>{result.loading ? <p role="status">불러오는 중...</p> : result.failed ? <ErrorState message="큐레이션을 불러오지 못했어요." onRetry={result.retry} /> : <Link href={`/discover/curation/${theme.id}`}><div className={`${styles.curationImage} bg-accent-soft`}>{movie?.poster_url && <Image src={movie.poster_url} alt="" fill sizes="(max-width: 1023px) 100vw, 448px" />}</div><p className={styles.curationTitle}>{theme.title}</p><p className={styles.curationCaption}>{movie ? theme.description : "표시할 영화가 없어요."}</p></Link>}{result.data?.truncated && <p role="status">조회 범위 제한</p>}</li>;
      })}</ul>
    </SectionShell>
    <footer className={styles.footer}>
      <Image src="/brand/foglio-logo.png" width={150} height={68} alt="Foglio" className={styles.footerLogo} />
      <p className={styles.footerTagline}>영화를 발견하고, 기록하고, 취향을 쌓아가는 곳.</p>
      <p className={styles.credits}>영화 데이터: TMDB, OTT 제공 정보: JustWatch</p>

    </footer>
  </div>;
}

const CURATIONS = [
  { id: "lingering", title: "여운이 오래 남는 영화", description: "인연과 선택에 관한 이야기" },
  { id: "space", title: "우주로 떠나는 영화", description: "미지의 세계를 탐험하는 SF" },
  { id: "visual", title: "영상미에 빠져드는 순간", description: "화면 속 풍경이 기억에 남는 작품" },
];

// 시안에서 먼저 보이는 장르 순서를 보존하고 나머지 항목도 같은 목록에서 탐색한다.
const GENRE_ORDER = [878, 10749, 12, 35, 53, 18, 28, 16, 80, 99, 10751, 14, 36, 27, 10402, 9648, 10770, 10752, 37];
const HOME_GENRES = GENRE_ORDER.flatMap((id) => GENRES.filter((genre) => genre.id === id));
