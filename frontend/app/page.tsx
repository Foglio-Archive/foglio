const services = [
  { name: "Frontend", detail: "Next.js · :3000" },
  { name: "Web API", detail: "FastAPI · :8000 · SQLite" },
  { name: "AI API", detail: "FastAPI · :8001" },
  { name: "Game API", detail: "FastAPI · :8002" },
];

export default function Home() {
  return (
    <main className="mx-auto flex w-full max-w-2xl flex-1 flex-col justify-center gap-8 px-6 py-24">
      <div>
        <h1 className="text-4xl font-semibold tracking-tight">Foglio</h1>
        <p className="mt-2 text-zinc-600 dark:text-zinc-400">
          개인의 영화 취향을 기록하는 AI 기반 OTT 영화 아카이브
        </p>
      </div>
      <section>
        <h2 className="text-sm font-medium uppercase tracking-wide text-zinc-500">
          초기 구성 상태 (FGL-01)
        </h2>
        <ul className="mt-3 divide-y divide-zinc-200 rounded-lg border border-zinc-200 dark:divide-zinc-800 dark:border-zinc-800">
          {services.map((s) => (
            <li key={s.name} className="flex justify-between px-4 py-3">
              <span className="font-medium">{s.name}</span>
              <span className="text-zinc-500">{s.detail}</span>
            </li>
          ))}
        </ul>
      </section>
    </main>
  );
}
