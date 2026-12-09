"use client";

import Image from "next/image";
import Link from "next/link";
import { usePathname } from "next/navigation";

type Section = "home" | "explore" | "game" | "profile";

const NAV: { label: string; href: string; section: Section }[] = [
  { label: "홈", href: "/", section: "home" },
  { label: "탐색", href: "/search", section: "explore" },
  { label: "게임", href: "/quiz", section: "game" },
];

// Figma 헤더의 메뉴 시작 위치(375, 465, 566px)를 맞추는 항목 폭이다.
const NAV_WIDTH: Record<Section, string> = { home: "w-[90px]", explore: "w-[101px]", game: "", profile: "" };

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
    // Figma 2:33 Header / desktop: 높이 96px, 테두리 없이 배경색만 쓴다.
    <header className="bg-paper">
      <div className="mx-auto flex h-24 w-full max-w-[1920px] items-center pr-[52px] pl-[54px]">
        {/* 명세 2.1.3: 로고는 이미지 자산이며 헤더 영역은 약 154x70px이다. */}
        <Link href="/" aria-label="Foglio 홈" className="shrink-0">
          <Image src="/brand/foglio-logo.png" alt="Foglio" width={154} height={70} loading="eager" />
        </Link>
        {/* Figma: 로고와 메뉴 사이 1x30px 구분선 (x 300) */}
        <span aria-hidden="true" className="ml-[92px] h-[30px] w-px shrink-0 bg-line" />
        <nav aria-label="주요 메뉴" className="ml-[74px] flex items-center">
          {NAV.map((item) => {
            const active = item.section === section;
            return (
              <Link
                key={item.href}
                href={item.href}
                aria-current={active ? "page" : undefined}
                className={`relative text-[23px] leading-none font-bold text-ink hover:text-accent ${NAV_WIDTH[item.section]}`}
              >
                {item.label}
                {/* Figma 3:14: 활성 메뉴 밑줄은 54x5px, 글자 시작보다 2px 왼쪽에 둔다. */}
                {active && <span aria-hidden="true" className="absolute top-[39px] -left-0.5 h-[5px] w-[54px] rounded-full bg-accent" />}
              </Link>
            );
          })}
        </nav>
        <div className="ml-auto flex items-center">
          <Link href="/search" aria-label="검색" title="검색" className="hover:opacity-70">
            <Image src="/icons/search.svg" alt="" width={34} height={34} />
          </Link>
          {/* WF-16 알림 드롭다운은 공통 UI PR에서 연결한다. */}
          <button type="button" aria-label="알림" title="알림" className="ml-[39px] hover:opacity-70">
            <Image src="/icons/bell.svg" alt="" width={34} height={34} />
          </button>
          <Link
            href="/mypage/archive"
            aria-label="나의 아카이브"
            title="나의 아카이브"
            aria-current={section === "profile" ? "page" : undefined}
            className={`ml-[42px] block size-12 overflow-hidden rounded-full ${section === "profile" ? "ring-2 ring-accent ring-offset-2 ring-offset-paper" : ""}`}
          >
            {/* 프로필 사진은 /api/me 연동 전까지 Figma 기본 이미지를 쓴다. */}
            <Image src="/brand/default-avatar.jpg" alt="" width={48} height={48} className="size-12 object-cover" />
          </Link>
        </div>
      </div>
    </header>
  );
}
