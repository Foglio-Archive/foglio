"use client";

import Image from "next/image";
import Link from "next/link";
import { usePathname } from "next/navigation";

import { useCurrentUser } from "@/components/layout/useCurrentUser";
import { NotificationBell } from "@/components/notification/NotificationBell";
import { avatarSrc } from "@/lib/design/avatars";

type Section = "home" | "explore" | "game" | "profile";

const NAV: { label: string; href: string; section: Section }[] = [
  { label: "홈", href: "/", section: "home" },
  { label: "탐색", href: "/search", section: "explore" },
  { label: "게임", href: "/quiz", section: "game" },
];

// Figma 헤더의 메뉴 시작 위치(375, 465, 566px)를 맞추는 항목 폭이다.
const NAV_WIDTH: Record<Section, string> = { home: "lg:w-[90px]", explore: "lg:w-[101px]", game: "", profile: "" };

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
  const user = useCurrentUser();

  return (
    // Figma 2:33 Header / desktop: 높이 96px, 테두리 없이 배경색만 쓴다.
    // lg(1024px) 이상은 Figma 치수 그대로, 그보다 좁으면 간격과 크기만 줄여 한 줄에 둔다.
    <header className="bg-paper">
      <div className="mx-auto flex h-24 w-full max-w-[1920px] items-center px-4 sm:px-8 lg:pr-[52px] lg:pl-[54px]">
        {/* 명세 2.1.3: 로고는 이미지 자산이며 헤더 영역은 약 154x70px이다. */}
        <Link href="/" aria-label="Foglio 홈" className="shrink-0">
          <Image src="/brand/foglio-logo.png" alt="Foglio" width={154} height={70} loading="eager" className="h-auto w-24 sm:w-28 lg:w-[154px]" />
        </Link>
        {/* Figma: 로고와 메뉴 사이 1x30px 구분선 (x 300) */}
        <span aria-hidden="true" className="hidden h-[30px] w-px shrink-0 bg-line lg:ml-[92px] lg:block" />
        <nav aria-label="주요 메뉴" className="ml-3 flex shrink-0 items-center gap-3 whitespace-nowrap sm:ml-6 sm:gap-6 lg:ml-[74px] lg:gap-0">
          {NAV.map((item) => {
            const active = item.section === section;
            return (
              <Link
                key={item.href}
                href={item.href}
                aria-current={active ? "page" : undefined}
                className={`relative text-base leading-none font-bold text-ink hover:text-accent sm:text-lg lg:text-[23px] ${NAV_WIDTH[item.section]}`}
              >
                {item.label}
                {/* Figma 3:14: 활성 메뉴 밑줄은 54x5px, 글자 시작보다 2px 왼쪽에 둔다. */}
                {active && <span aria-hidden="true" className="absolute top-7 -left-0.5 h-1 w-full rounded-full bg-accent lg:top-[39px] lg:h-[5px] lg:w-[54px]" />}
              </Link>
            );
          })}
        </nav>
        <div className="ml-auto flex shrink-0 items-center">
          <Link href="/search" aria-label="검색" title="검색" className="hover:opacity-70">
            <Image src="/icons/search.svg" alt="" width={34} height={34} className="size-6 lg:size-[34px]" />
          </Link>
          <div className="ml-3 sm:ml-5 lg:ml-[39px]">
            <NotificationBell />
          </div>
          <Link
            href="/mypage/archive"
            aria-label="나의 아카이브"
            title="나의 아카이브"
            aria-current={section === "profile" ? "page" : undefined}
            className={`ml-3 block size-9 shrink-0 overflow-hidden rounded-full sm:ml-5 lg:ml-[42px] lg:size-12 ${section === "profile" ? "ring-2 ring-accent ring-offset-2 ring-offset-paper" : ""}`}
          >
            {/* 사용자 정보를 받기 전에는 다른 사진이 잠깐 보이지 않게 빈 원만 둔다. */}
            {user ? (
              <Image src={avatarSrc(user.avatar_id)} alt="" width={48} height={48} className="size-full object-cover" />
            ) : (
              <span aria-hidden="true" className="block size-full bg-line" />
            )}
          </Link>
        </div>
      </div>
    </header>
  );
}
