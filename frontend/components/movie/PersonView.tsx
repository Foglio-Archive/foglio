"use client";

import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { useRecordsVersion } from "@/components/archive/useWatched";
import { ArtistPortrait, FavoriteArtistButton, roleLabel } from "@/components/taste/ArtistIdentity";
import { getPerson, getPersonMovies, type PersonDetail, type FilmographyItem, type FilmographySort } from "@/lib/api/people";
import { ApiError } from "@/lib/api/errors";
import { tasteErrorMessage } from "@/lib/api/taste";
import type { Page } from "@/lib/types/movie";
import { MovieCard } from "@/components/discover/MovieCard";
import { Dropdown, Pagination } from "@/components/discover/CollectionControls";
import { EmptyState, ErrorState, Skeleton } from "@/components/ui/States";
import styles from "@/components/search/Search.module.css";
import discoverStyles from "@/components/discover/Discover.module.css";
import tasteStyles from "@/components/taste/Taste.module.css";

const ROLE_ORDER = ["director", "actor", "other"];
const WATCHED = [{ value: "all", label: "전체" }, { value: "yes", label: "본 영화" }, { value: "no", label: "안 본 영화" }];
const SORTS: { value: FilmographySort; label: string }[] = [
  { value: "release_desc", label: "최신순" },
  { value: "release_asc", label: "오래된순" },
  { value: "popular", label: "인기순" },
  { value: "rating", label: "평점순" },
];

// 소개 첫 문장만 머리에 한 줄로 보여 주고, 전체는 접은 "더 보기"에 둔다.
function firstSentence(text: string) {
  return text.split(/(?<=[.!?。])\s|\n/)[0].trim();
}

// 이 사람의 역할과 관람 여부를 카드 셋째 줄에 강조색으로 보여 준다.
function roleNote(item: FilmographyItem) {
  return [item.roles.map(roleLabel).join(" / "), item.movie.watched ? "봤어요" : null].filter(Boolean).join(" · ");
}

// 모든 활동 역할을 표시하고 관람, 별점, 즐겨찾기 변경 시 상세와 작품을 함께 갱신한다.
export function PersonView({ id }: { id: number }) {
  const router = useRouter();
  const [page, setPage] = useState(1);
  const [role, setRole] = useState("all");
  const [watched, setWatched] = useState("all");
  const [sort, setSort] = useState<FilmographySort>("release_desc");
  const [attempt, setAttempt] = useState(0);
  const [result, setResult] = useState<{ key: string; person?: PersonDetail; movies?: Page<FilmographyItem>; missing?: boolean; error?: unknown } | null>(null);
  const version = useRecordsVersion();
  const key = JSON.stringify([id, page, role, watched, sort, attempt, version]);
  useEffect(() => {
    const controller = new AbortController();
    Promise.all([getPerson(id, controller.signal), getPersonMovies(id, page, role, watched, sort, controller.signal)]).then(
      ([person, movies]) => !controller.signal.aborted && setResult({ key, person, movies }),
      (error: unknown) => !controller.signal.aborted && setResult({ key, missing: error instanceof ApiError && error.status === 404, error }),
    );
    return () => controller.abort();
    // key가 조회 조건과 기록 버전을 모두 담는다.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key]);
  const current = result?.key === key ? result : null;
  const person = current?.person;
  const roles = person ? ROLE_ORDER.filter((value) => person.available_roles.includes(value)) : [];
  const born = person ? [person.birthday?.replaceAll("-", "."), person.birthplace].filter(Boolean).join(" · ") : "";
  const filter = (apply: () => void) => { apply(); setPage(1); };

  return <section className={discoverStyles.page} aria-label={person?.name ?? "아티스트 필모그래피"}>
    <button type="button" aria-label="뒤로가기" className={discoverStyles.back} onClick={() => { if (window.history.length > 1) window.history.back(); else router.push("/"); }}>‹ <span>뒤로</span></button>
    {!current ? <div role="status" aria-label="인물 정보 불러오는 중"><Skeleton className="h-48 motion-reduce:animate-none" /></div> : current.missing ? <EmptyState message="인물을 찾을 수 없어요." /> : current.error ? <ErrorState message={tasteErrorMessage(current.error, "인물 정보를 불러오지 못했어요.")} onRetry={() => setAttempt((value) => value + 1)} /> : person && current.movies && <>
      <header className={tasteStyles.personHeader}>
        <div className={tasteStyles.personPortrait}><ArtistPortrait name={person.name} url={person.profile_url} sizes="(max-width: 639px) 120px, 188px" /></div>
        <div className={tasteStyles.personInfo}>
          <h1>{person.name}</h1>
          {(person.original_name || person.roles.length > 0) && <p className={tasteStyles.personMeta}>{[person.original_name, person.roles.map(roleLabel).join(" / ")].filter(Boolean).join(" · ")}</p>}
          {born && <p className={tasteStyles.personBorn}>{born}</p>}
          {person.biography && <p className={tasteStyles.personLead} title={firstSentence(person.biography)}>{firstSentence(person.biography)}</p>}
        </div>
        <FavoriteArtistButton id={person.id} name={person.name} favorite={person.favorite} labeled />
      </header>
      {person.biography && <details className={tasteStyles.personBio}><summary>아티스트 소개 더 보기</summary><p>{person.biography}</p></details>}
      <hr className={tasteStyles.personDivider} />
      <h2 className={tasteStyles.personSection}>필모그래피</h2>
      <div className={`${styles.filters} ${tasteStyles.personFilters}`}>
        <div role="group" aria-label="필모그래피 역할" className="contents">
          {["all", ...roles].map((value) => <button key={value} type="button" className={styles.chip} aria-pressed={role === value} onClick={() => filter(() => setRole(value))}>{value === "all" ? "전체" : roleLabel(value)}</button>)}
        </div>
        <Dropdown closeOnSelect active={watched !== "all"} label={watched === "no" ? "안 본 영화" : "본 영화"}>
          <div role="radiogroup" aria-label="관람 여부" className={styles.options}>
            {WATCHED.map((option) => <label key={option.value} className={styles.option}><input type="radio" name="person-watched" checked={watched === option.value} onChange={() => filter(() => setWatched(option.value))} />{option.label}</label>)}
          </div>
        </Dropdown>
        <Dropdown closeOnSelect label={SORTS.find((option) => option.value === sort)?.label ?? "최신순"}>
          <div role="radiogroup" aria-label="정렬" className={styles.options}>
            {SORTS.map((option) => <label key={option.value} className={styles.option}><input type="radio" name="person-sort" checked={sort === option.value} onChange={() => filter(() => setSort(option.value))} />{option.label}</label>)}
          </div>
        </Dropdown>
      </div>
      {current.movies.truncated && <p role="status">조회 범위 제한</p>}
      {current.movies.items.length ? <ul className={`${styles.grid} ${tasteStyles.personGrid}`}>{current.movies.items.map((item) => <li key={item.movie.id}><MovieCard movie={item.movie} classes={{ ...styles, cardNote: tasteStyles.personNote }} meta={[item.movie.release_year, item.movie.rating !== null ? `★ ${item.movie.rating.toFixed(1)}` : null].filter(Boolean).join(" · ")} note={roleNote(item)} /></li>)}</ul> : <EmptyState message={person.roles.length ? "조건에 맞는 작품이 없어요." : "참여 작품이 없어요."} />}
      <Pagination page={current.movies.page} totalPages={current.movies.total_pages} hasNext={current.movies.has_next} onPage={setPage} />
    </>}
  </section>;
}
