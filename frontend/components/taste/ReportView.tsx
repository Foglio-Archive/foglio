"use client";

import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { Poster } from "@/components/movie/Poster";
import { EmptyState, ErrorState, Skeleton } from "@/components/ui/States";
import { isApiError } from "@/lib/api/errors";
import { analyzeTaste, tasteAnalysisError, tasteErrorMessage } from "@/lib/api/taste";
import { genreGradient, reportGenres } from "@/lib/design/report";
import type { TasteAnalysis, TasteReport } from "@/lib/types/taste";
import { ArtistPortrait } from "./ArtistIdentity";
import { useTasteReport } from "./useTaste";
import { TasteSelect } from "./TasteSelect";
import styles from "./Taste.module.css";

type AnalysisState =
  | { status: "idle" }
  | { status: "loading" }
  | { status: "done"; result: TasteAnalysis }
  | { status: "error"; message: string; retryable: boolean };

type ReportAnalysisProps = {
  report: TasteReport;
  notice: string | null;
  onReportChanged: (notice: string) => void;
  onAnalysisStart: () => void;
};

// 분석은 통계와 별도 상태로 둔다. revision이 바뀌면 key로 다시 만들어져 이전 기록의 결과나 늦은 응답을 남기지 않는다.
function ReportAnalysis({ report, notice, onReportChanged, onAnalysisStart }: ReportAnalysisProps) {
  const [state, setState] = useState<AnalysisState>({ status: "idle" });
  const controller = useRef<AbortController | null>(null);
  useEffect(() => () => controller.current?.abort(), []);
  const empty = report.watched_count === 0;
  // 같은 revision이 돌아와도 재시도할 수 있게 하고, 안내는 재마운트 뒤에도 부모에 남긴다.
  const reportChanged = () => {
    setState({ status: "idle" });
    onReportChanged("관람 기록이 바뀌어 리포트를 다시 불러왔어요. 다시 분석해 주세요.");
  };
  const start = () => {
    controller.current?.abort();
    const current = new AbortController();
    controller.current = current;
    onAnalysisStart();
    setState({ status: "loading" });
    analyzeTaste(report.year, report.revision, current.signal).then(
      (result) => {
        if (current.signal.aborted) return;
        // 서버가 다른 revision 기준으로 답했다면 지금 통계와 맞지 않으므로 버리고 리포트부터 다시 읽는다.
        if (result.report_revision !== report.revision) { reportChanged(); return; }
        setState({ status: "done", result });
      },
      (error: unknown) => {
        if (current.signal.aborted) return;
        if (isApiError(error, "REPORT_CHANGED")) { reportChanged(); return; }
        setState({ status: "error", ...tasteAnalysisError(error) });
      },
    );
  };
  const loading = state.status === "loading";
  return <aside className={styles.analysis} aria-labelledby="analysis-title" aria-busy={loading}>
    <div className={styles.analysisHead}>
      <div><h2 id="analysis-title">키노의 AI 취향 분석</h2><p>{empty ? "영화를 관람 기록에 남기면 분석을 시작할 수 있어요." : loading ? "키노가 관람 기록을 살펴보고 있어요." : "관람 기록을 바탕으로 분석해 보세요."}</p></div>
      {!(state.status === "error" && !state.retryable) && <button type="button" disabled={empty || loading} onClick={start}>{loading ? "분석 중..." : state.status === "idle" ? "AI 분석 시작" : "다시 분석"}</button>}
    </div>
    {state.status === "idle" && notice && <p role="alert" className={styles.analysisError}>{notice}</p>}
    {state.status === "error" && <p role="alert" className={styles.analysisError}>{state.message}</p>}
    {state.status === "done" && <div className={styles.analysisResult} role="status">
      <p className={styles.analysisSummary}>{state.result.summary}</p>
      {state.result.recommendations.length ? <ol className={styles.analysisMovies} aria-label="키노가 고른 다음 영화">
        {state.result.recommendations.map((movie) => <li key={movie.id}><Link href={`/movies/${movie.id}`} className={styles.analysisMovie}>
          <Poster title={movie.title} posterUrl={movie.poster_url} posterPath={movie.poster_path} genreIds={movie.genre_ids} sizes="96px" className={styles.analysisPoster} />
          <div><h3 title={movie.title}>{movie.title}</h3>{movie.release_year && <span>{movie.release_year}</span>}<p>{movie.reason}</p></div>
        </Link></li>)}
      </ol> : <p className={styles.analysisEmpty}>지금은 함께 추천할 작품을 찾지 못했어요.</p>}
    </div>}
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
function ReportContent({ report, notice, onReportChanged, onAnalysisStart }: ReportAnalysisProps) {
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
    <ReportAnalysis key={`${report.year ?? "all"}:${report.revision}`} report={report} notice={notice} onReportChanged={onReportChanged} onAnalysisStart={onAnalysisStart} />
  </>;
}

// 전체 기록에서 받은 연도 목록을 기간 전환 중에도 유지한다.
export function ReportView() {
  const [year, setYear] = useState<number | null>(null);
  const { data, error, loading, retry } = useTasteReport(year);
  // 안내는 분석 패널의 revision별 수명보다 오래 유지하고 새 분석이나 기간 선택 때 지운다.
  const [notice, setNotice] = useState<string | null>(null);
  const [years, setYears] = useState<{ report: TasteReport | null; values: number[] }>({ report: null, values: [] });
  if (data && data !== years.report) setYears({ report: data, values: data.available_years });
  return <section className={styles.page} aria-labelledby="report-title" aria-busy={loading}>
    <header className={`${styles.header} ${styles.reportHeader}`}><div><h1 id="report-title">취향 리포트</h1><p>당신의 관람 기록으로 발견한 영화 취향.</p></div><TasteSelect label="리포트 기간" value={String(year ?? "all")} options={[{ value: "all", label: "전체 기간" }, ...years.values.map((value) => ({ value: String(value), label: `${value}년` }))]} onChange={(value) => { setNotice(null); setYear(value === "all" ? null : Number(value)); }} /></header>
    {error ? <div className={styles.state}><ErrorState message={tasteErrorMessage(error, "취향 리포트를 불러오지 못했어요.")} onRetry={retry} /></div> : !data ? <div role="status" aria-label="취향 리포트 불러오는 중" className={styles.reportLoading}><Skeleton className="h-[122px] motion-reduce:animate-none" /><Skeleton className="mt-8 h-[316px] motion-reduce:animate-none" /></div> : <ReportContent report={data} notice={notice} onReportChanged={(message) => { setNotice(message); retry(); }} onAnalysisStart={() => setNotice(null)} />}
  </section>;
}
