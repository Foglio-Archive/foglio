"use client";

import Image from "next/image";
import type { ReactNode } from "react";
import { Dropdown } from "./CollectionControls";
import { SORTS } from "./collectionQuery";
import baseStyles from "@/components/search/Search.module.css";
import type { Genre, Provider } from "@/lib/api/catalog";
import type { SearchQuery, SearchSort } from "@/lib/api/movies";
import type { ProviderCode } from "@/lib/types/auth";
import { ottLogoSrc } from "@/lib/design/providers";

// 장르와 구독 선택 규칙은 검색과 더보기에서 공유하고 시안에 따른 순서와 크기만 주입한다.
export function MovieFilters({ query, update, subscriptions, classes = baseStyles, sorts = SORTS, showProviderFilter = true, genres, providers, extra }: {
  query: SearchQuery; update: (patch: Partial<SearchQuery>) => void; subscriptions: ProviderCode[];
  genres: Genre[]; providers: Provider[]; classes?: Record<string, string>; sorts?: { value: SearchSort; label: string }[]; showProviderFilter?: boolean; extra?: ReactNode;
}) {
  const styles = classes;
  // 전체 범위에서는 필터 가능한 모든 OTT를, 내 OTT 범위에서는 구독 중인 OTT만 고를 수 있다.
  const choices = providers.filter((provider) => provider.available_for_filter && (query.scope === "all" || subscriptions.some((code) => code === provider.code)));
  const providerFilter = (<Dropdown classes={styles} label={query.providerCodes.length ? `OTT ${query.providerCodes.length}` : "OTT"} active={query.providerCodes.length > 0} disabled={choices.length === 0} disabledHint="구독 중인 OTT를 개인 설정에서 골라 주세요">
          <fieldset className={styles.options}>
            <legend className="sr-only">{query.scope === "all" ? "OTT 선택" : "구독 OTT 선택"}</legend>
            {choices.map((provider) => (
              <label key={provider.code} className={styles.option}>
                <input type="checkbox" checked={query.providerCodes.some((code) => code === provider.code)} onChange={() => update({ providerCodes: toggle(query.providerCodes, provider.code as ProviderCode) })} />
                <Image src={ottLogoSrc(provider.code)} alt="" width={24} height={24} className="h-6 w-6 object-contain" />{provider.name}
              </label>
            ))}
          </fieldset>
        </Dropdown>);
  return (
      <div className={styles.filters} role="group" aria-label="탐색 필터">
        <button type="button" aria-pressed={query.scope === "all"} className={styles.chip} onClick={() => update({ scope: "all" })}>전체</button>
        <button type="button" aria-pressed={query.scope === "my_ott"} className={styles.chip} onClick={() => update({ scope: "my_ott" })}>내 OTT</button>
        <Dropdown classes={styles} label={query.genreIds.length ? `장르 ${query.genreIds.length}` : "장르"} active={query.genreIds.length > 0}>
          <fieldset className={styles.options}>
            <legend className="sr-only">장르 선택</legend>
            {genres.map((genre) => (
              <label key={genre.id} className={styles.option}>
                <input type="checkbox" checked={query.genreIds.includes(genre.id)} onChange={() => update({ genreIds: toggle(query.genreIds, genre.id) })} />
                {genre.name}
              </label>
            ))}
          </fieldset>
          {query.genreIds.length > 0 && <button type="button" className={styles.reset} onClick={() => update({ genreIds: [] })}>장르 선택 해제</button>}
        </Dropdown>
        {showProviderFilter && providerFilter}
        {extra ?? <Dropdown classes={styles} closeOnSelect label={sorts.find((option) => option.value === query.sort)?.label ?? "인기순"}>
          <div role="radiogroup" aria-label="정렬" className={styles.options}>
            {sorts.map((option) => (
              <label key={option.value} className={styles.option}>
                <input type="radio" name="collection-sort" checked={query.sort === option.value} onChange={() => update({ sort: option.value })} />
                {option.label}
              </label>
            ))}
          </div>
        </Dropdown>}
      </div>
  );
}

// 선택 순서를 유지하고 해제한 항목만 제거한다.
function toggle<T>(list: T[], value: T): T[] {
  return list.includes(value) ? list.filter((item) => item !== value) : [...list, value];
}
