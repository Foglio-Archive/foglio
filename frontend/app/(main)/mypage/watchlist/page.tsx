import { WatchlistView } from "@/components/archive/WatchlistView";

// WF-15. 목록, 정렬, OTT 범위는 브라우저에서 /api/me/watchlist로 불러온다.
export default function WatchlistPage() {
  return <WatchlistView />;
}
