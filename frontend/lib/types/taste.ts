import type { MovieSummary, Page, PersonSummary } from "./movie";

export type ArtistRole = "all" | "director" | "actor";
export type ArtistSort = "recent" | "name" | "watched_count";
export type FavoriteArtist = { person: PersonSummary; added_at: string; watched_count: number };
export type ArtistPage = Page<FavoriteArtist> & { counts: Record<ArtistRole, number> };
export type GenreStat = { id: number; name: string; count: number; percentage: number };
export type TasteReport = {
  year: number | null;
  available_years: number[];
  revision: string;
  watched_count: number;
  runtime_minutes: number;
  runtime_known_count: number;
  genre_count: number;
  genre_occurrences: number;
  genres: GenreStat[];
  monthly: { month: string; count: number }[];
  top_artists: (PersonSummary & { watched_count: number })[];
};

// FGL-10 취향 분석 계약(docs/contracts/FGL-10-taste.md 3장). 추천은 MovieSummary에 이유 한 줄을 더한 0~3편이다.
export type TasteRecommendation = MovieSummary & { reason: string };
export type TasteAnalysis = { report_revision: string; summary: string; recommendations: TasteRecommendation[] };
