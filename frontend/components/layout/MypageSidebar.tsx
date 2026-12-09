"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";

// Figma 명세 4.2 메뉴 순서. 티켓 컬렉션(/mypage/archive/collection)도 나의 아카이브를 활성으로 둔다.
const MENU = [
  { label: "나의 아카이브", href: "/mypage/archive" },
  { label: "취향 리포트", href: "/mypage/report" },
  { label: "좋아하는 아티스트", href: "/mypage/artists" },
  { label: "보고 싶은 목록", href: "/mypage/watchlist" },
  { label: "개인 설정", href: "/mypage/settings" },
];

export function MypageSidebar() {
  const pathname = usePathname();

  return (
    <aside className="flex w-full shrink-0 flex-col gap-8 py-12 lg:w-72">
      {/* 프로필 사진과 닉네임은 /api/me 연동 PR에서 실제 값으로 바꾼다. */}
      <div className="flex flex-col items-center gap-3">
        <div className="size-24 rounded-full bg-accent-soft" aria-hidden="true" />
        <p className="text-lg font-bold">닉네임</p>
      </div>
      <nav aria-label="마이페이지 메뉴">
        <ul className="flex flex-col gap-1">
          {MENU.map((item) => {
            const active = pathname === item.href || pathname.startsWith(`${item.href}/`);
            return (
              <li key={item.href}>
                <Link
                  href={item.href}
                  aria-current={active ? "page" : undefined}
                  className={
                    active
                      ? "block rounded-lg bg-accent-soft px-4 py-3 font-bold text-accent"
                      : "block rounded-lg px-4 py-3 text-ink hover:bg-accent-soft/50"
                  }
                >
                  {item.label}
                </Link>
              </li>
            );
          })}
        </ul>
      </nav>
    </aside>
  );
}
