import type { Page, PersonSummary } from "./movie";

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
