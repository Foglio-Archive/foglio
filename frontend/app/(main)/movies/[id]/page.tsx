import { Suspense } from "react";

import { MovieDetailSkeleton, MovieDetailView } from "@/components/movie/MovieDetailView";

type Props = {
  params: Promise<{ id: string }>;
  searchParams: Promise<{ [key: string]: string | string[] | undefined }>;
};

// 요청 시점의 경로와 쿼리는 Suspense 안에서만 읽는다.
async function MovieDetailContent({ params, searchParams }: Props) {
  const [{ id }, query] = await Promise.all([params, searchParams]);
  const movieId = /^\d+$/.test(id) && Number.isSafeInteger(Number(id)) ? Number(id) : 0;
  return <MovieDetailView key={movieId} id={movieId} mockRatingError={query.mock_rating === "error"} />;
}

// 정적 셸에는 상세 로딩 자리를 남겨 동적 경로 접근을 격리한다.
export default function MovieDetailPage(props: Props) {
  return (
    <Suspense fallback={<MovieDetailSkeleton />}>
      <MovieDetailContent {...props} />
    </Suspense>
  );
}
