import "server-only";

// Server-side only. Never prefix these with NEXT_PUBLIC_: backend DNS must not reach the browser.
export const apiConfig = {
  web: process.env.WEB_INTERNAL_URL ?? "http://localhost:8000",
  ai: process.env.AI_INTERNAL_URL ?? "http://localhost:8001",
  game: process.env.GAME_INTERNAL_URL ?? "http://localhost:8002",
} as const;
