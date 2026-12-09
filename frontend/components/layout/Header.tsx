"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";

type Section = "home" | "explore" | "game" | "profile";

const NAV: { label: string; href: string; section: Section }[] = [
  { label: "홈", href: "/", section: "home" },
  { label: "탐색", href: "/search", section: "explore" },
  { label: "게임", href: "/quiz", section: "game" },
];

// Figma 명세 4.1: 영화 상세와 인물은 탐색, 홈 더보기는 홈, 마이페이지는 프로필을 활성으로 표시한다.
function activeSection(pathname: string): Section {
  if (pathname.startsWith("/mypage")) return "profile";
  if (pathname.startsWith("/quiz")) return "game";
  if (
    pathname.startsWith("/search") ||
    pathname.startsWith("/movies") ||
    pathname.startsWith("/people")
  ) {
    return "explore";
  }
  return "home";
}

export function Header() {
  const section = activeSection(usePathname());

  return (
    <header className="border-b border-line bg-paper">
      <div className="mx-auto flex h-24 w-full max-w-[1920px] items-center gap-16 px-16">
        {/* 로고 이미지 자산을 받기 전까지 쓰는 자리 표시. 명세상 로고는 텍스트로 재현하지 않는다. */}
        <Link href="/" aria-label="Foglio 홈" className="font-serif text-3xl font-bold">
          Foglio
        </Link>
        <nav aria-label="주요 메뉴" className="flex gap-10">
          {NAV.map((item) => {
            const active = item.section === section;
            return (
              <Link
                key={item.href}
                href={item.href}
                aria-current={active ? "page" : undefined}
                className={
                  active
                    ? "border-b-2 border-accent pb-1 font-bold text-accent"
                    : "border-b-2 border-transparent pb-1 text-ink hover:text-accent"
                }
              >
                {item.label}
              </Link>
            );
          })}
        </nav>
        <div className="ml-auto flex items-center gap-6">
          <Link href="/search" aria-label="검색" title="검색" className="hover:text-accent">
            <SearchIcon />
          </Link>
          {/* WF-16 알림 드롭다운은 공통 UI PR에서 연결한다. */}
          <button type="button" aria-label="알림" title="알림" className="hover:text-accent">
            <BellIcon />
          </button>
          <Link
            href="/mypage/archive"
            aria-label="나의 아카이브"
            title="나의 아카이브"
            aria-current={section === "profile" ? "page" : undefined}
            className={
              section === "profile"
                ? "grid size-10 place-items-center rounded-full bg-accent-soft text-accent ring-2 ring-accent"
                : "grid size-10 place-items-center rounded-full bg-accent-soft text-ink-muted"
            }
          >
            <ProfileIcon />
          </Link>
        </div>
      </div>
    </header>
  );
}

function SearchIcon() {
  return (
    <svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true">
      <circle cx="11" cy="11" r="7" />
      <path d="m20 20-3.5-3.5" />
    </svg>
  );
}

function BellIcon() {
  return (
    <svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true">
      <path d="M6 8a6 6 0 0 1 12 0c0 7 3 9 3 9H3s3-2 3-9" />
      <path d="M10.3 21a1.9 1.9 0 0 0 3.4 0" />
    </svg>
  );
}

function ProfileIcon() {
  return (
    <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true">
      <circle cx="12" cy="8" r="4" />
      <path d="M4 21a8 8 0 0 1 16 0" />
    </svg>
  );
}
