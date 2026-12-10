import type { SearchQuery, SearchSort } from "@/lib/api/mock/search";
import { GENRES } from "@/lib/design/genres";
import { PROVIDERS } from "@/lib/design/providers";
import type { ProviderCode } from "@/lib/types/auth";

export const SORTS: { value: SearchSort; label: string }[] = [
  { value: "popular", label: "인기순" },
  { value: "rating", label: "평점순" },
  { value: "release_desc", label: "최신순" },
  { value: "release_asc", label: "오래된 순" },
];

// 조건을 모두 주소에 두어 상세에서 뒤로 왔을 때 같은 검색, 필터, 페이지로 돌아오게 한다.
export function readQuery(params: URLSearchParams, defaultSort: SearchSort = "popular"): SearchQuery {
  const list = (key: string) => (params.get(key) ?? "").split(",").filter(Boolean);
  const sort = params.get("sort") as SearchSort | null;
  return {
    q: params.get("q") ?? "",
    scope: params.get("scope") === "my_ott" ? "my_ott" : "all",
    genreIds: list("genre_ids").map(Number).filter((id) => GENRES.some((genre) => genre.id === id)),
    providerCodes: list("provider_codes").filter((code): code is ProviderCode => PROVIDERS.some((provider) => provider.code === code)),
    sort: SORTS.some((option) => option.value === sort) ? (sort as SearchSort) : defaultSort,
    page: Math.max(1, Math.floor(Number(params.get("page"))) || 1),
  };
}

export function writeQuery(query: SearchQuery, keep: URLSearchParams, defaultSort: SearchSort = "popular"): string {
  const params = new URLSearchParams();
  if (query.q.trim()) params.set("q", query.q.trim());
  if (query.scope === "my_ott") params.set("scope", "my_ott");
  if (query.genreIds.length) params.set("genre_ids", query.genreIds.join(","));
  if (query.scope === "my_ott" && query.providerCodes.length) params.set("provider_codes", query.providerCodes.join(","));
  if (query.sort !== defaultSort) params.set("sort", query.sort);
  if (query.page > 1) params.set("page", String(query.page));
  // 확인용 mock 파라미터는 조건을 바꿔도 유지한다.
  for (const key of ["mock_state", "mock_subs", "artist"]) {
    const value = keep.get(key);
    if (value) params.set(key, value);
  }
  const text = params.toString();
  return text ? `?${text}` : "";
}

