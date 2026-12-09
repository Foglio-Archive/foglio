// 화면 구현 전 라우트가 열리는지만 확인하는 임시 본문. 각 WF 구현 PR에서 교체한다.
export function PagePlaceholder({ wf, title }: { wf: string; title: string }) {
  return (
    <section className="flex flex-1 flex-col gap-2 py-16">
      <p className="text-sm text-ink-muted">{wf}</p>
      <h1 className="text-3xl font-bold">{title}</h1>
      <p className="text-ink-muted">화면 구현 예정</p>
    </section>
  );
}
