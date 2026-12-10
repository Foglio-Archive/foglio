"use client";

import Link from "next/link";
import { useState } from "react";
import { EmptyState, ErrorState, Skeleton } from "@/components/ui/States";
import { tasteErrorMessage } from "@/lib/api/taste";
import { genreGradient, reportGenres } from "@/lib/design/report";
import type { TasteReport } from "@/lib/types/taste";
import { ArtistPortrait } from "./ArtistIdentity";
import { useTasteReport } from "./useTaste";
import { TasteSelect } from "./TasteSelect";
import styles from "./Taste.module.css";

// 분석 연결 전 안내도 revision이 바뀌면 초기화해 이전 통계의 상태를 남기지 않는다.
function ReportAnalysis({ watchedCount }: { watchedCount: number }) {
  const [requested, setRequested] = useState(false);
  return <aside className={styles.analysis} aria-labelledby="analysis-title">
    <div><h2 id="analysis-title">키노의 AI 취향 분석</h2><p>{watchedCount === 0 ? "영화를 관람 기록에 남기면 분석을 시작할 수 있어요." : "관람 기록을 바탕으로 분석해 보세요."}</p>{requested && <p role="status">AI 취향 분석은 준비 중이에요.</p>}</div>
    <button type="button" disabled={watchedCount === 0} onClick={() => setRequested(true)}>AI 분석 시작</button>
  </aside>;
}

// 월별 수치는 서버 범위를 유지하고 0건인 달도 읽을 수 있는 목록으로 제공한다.
function MonthlyChart({ report }: { report: TasteReport }) {
  const maximum = Math.max(1, ...report.monthly.map((month) => month.count));
  return <section className={styles.chart} aria-labelledby="monthly-title"><h2 id="monthly-title">월별 관람작</h2>
    {report.monthly.length ? <div className={styles.monthScroll}><ol className={styles.months}>{report.monthly.map((month, index) => <li key={month.month} aria-label={`${month.month} ${month.count}편`} title={`${month.month}: ${month.count}편`}>
      <div className={styles.barTrack}><span className={styles.bar} data-latest={index === report.monthly.length - 1} style={{ height: `${month.count / maximum * 153}px` }} /><span className={styles.barCount}>{month.count}</span></div>
      <span className={styles.monthLabel}>{report.year === null ? month.month.replace("-", ".") : `${Number(month.month.slice(5))}월`}</span>
    </li>)}</ol></div> : <div className={styles.chartEmpty}><p>아직 관람 기록이 없어요.</p></div>}
  </section>;
}

// 통계, 장르, 월별 기록과 TOP3를 한 번의 리포트 응답으로 표시한다.
function ReportContent({ report }: { report: TasteReport }) {
  const slices = reportGenres(report.genres);
  const missingRuntime = report.watched_count - report.runtime_known_count;
  return <>
    <dl className={styles.stats}>
      <div><dt>총 관람작</dt><dd>{report.watched_count.toLocaleString("ko-KR")}편</dd></div>
      <div><dt>총 러닝타임</dt><dd>{report.runtime_minutes.toLocaleString("ko-KR")}분</dd>{missingRuntime > 0 && <p className={styles.runtimeNote} title={`러닝타임 미상 ${missingRuntime}편 제외`}>러닝타임 미상 {missingRuntime}편 제외</p>}</div>
      <div><dt>장르</dt><dd>{report.genre_count}개</dd></div>
    </dl>
    <div className={styles.charts}>
      <section className={styles.chart} aria-labelledby="genres-title"><h2 id="genres-title">장르 분포</h2>{slices.length ? <div className={styles.genreChart}>
        <div className={styles.donut} style={{ background: genreGradient(slices) }} aria-hidden="true" />
        <ul className={styles.legend} aria-label="장르별 관람 비율">{slices.map((slice) => <li key={slice.id} title={`${slice.name} ${slice.count}회, ${slice.percentage.toFixed(2)}%`}><span className={styles.legendDot} style={{ background: slice.color }} /><span className={styles.genreName}>{slice.name}</span><strong>{Math.round(slice.percentage)}%</strong><span className="sr-only">, {slice.count}회</span></li>)}</ul>
      </div> : <div className={styles.chartEmpty}><p>분석할 장르 기록이 없어요.</p></div>}</section>
      <MonthlyChart report={report} />
    </div>
    <section className={styles.topSection} aria-labelledby="top-artists-title"><h2 id="top-artists-title">선호하는 아티스트 TOP 3</h2>
      {report.top_artists.length ? <ol className={styles.topArtists}>{report.top_artists.slice(0, 3).map((artist) => <li key={artist.id}><Link href={`/people/${artist.id}`} className={styles.topArtist}><div className={styles.topPortrait}><ArtistPortrait name={artist.name} url={artist.profile_url} sizes="128px" /></div><div><h3 title={artist.name}>{artist.name}</h3><p>관람 {artist.watched_count}편</p></div><span className={styles.chevron} aria-hidden="true">›</span></Link></li>)}</ol> : <div className={styles.topEmpty}><EmptyState message="관람 기록을 남기면 선호하는 아티스트를 찾을 수 있어요." action={<Link href="/search" className="text-accent underline">영화 탐색하기</Link>} /></div>}
    </section>
    {/* revision은 숫자나 시간으로 해석하지 않고 동일 여부에 따라 분석 상태를 교체한다. */}
    <ReportAnalysis key={report.revision} watchedCount={report.watched_count} />
  </>;
}

// 전체 기록에서 받은 연도 목록을 기간 전환 중에도 유지한다.
export function ReportView() {
  const [year, setYear] = useState<number | null>(null);
  const { data, error, loading, retry } = useTasteReport(year);
  const [years, setYears] = useState<{ report: TasteReport | null; values: number[] }>({ report: null, values: [] });
  if (data && data !== years.report) setYears({ report: data, values: data.available_years });
  return <section className={styles.page} aria-labelledby="report-title" aria-busy={loading}>
    <header className={`${styles.header} ${styles.reportHeader}`}><div><h1 id="report-title">취향 리포트</h1><p>당신의 관람 기록으로 발견한 영화 취향.</p></div><TasteSelect label="리포트 기간" value={String(year ?? "all")} options={[{ value: "all", label: "전체 기간" }, ...years.values.map((value) => ({ value: String(value), label: `${value}년` }))]} onChange={(value) => setYear(value === "all" ? null : Number(value))} /></header>
    {error ? <div className={styles.state}><ErrorState message={tasteErrorMessage(error, "취향 리포트를 불러오지 못했어요.")} onRetry={retry} /></div> : !data ? <div role="status" aria-label="취향 리포트 불러오는 중" className={styles.reportLoading}><Skeleton className="h-[122px] motion-reduce:animate-none" /><Skeleton className="mt-8 h-[316px] motion-reduce:animate-none" /></div> : <ReportContent report={data} />}
  </section>;
}
