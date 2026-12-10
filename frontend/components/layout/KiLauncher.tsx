"use client";

import { KinoPanel } from "@/components/kino/KinoPanel";
import { useKinoChat } from "@/components/kino/useKinoChat";

// 서비스 화면을 옮겨도 같은 대화를 유지하도록 기존 고정 버튼에 패널을 연결한다.
export function KiLauncher() {
  const chat = useKinoChat();
  return (
    <>
      <button
        type="button"
        aria-label="키노 AI 열기"
        title="키노 AI"
        aria-haspopup="dialog"
        aria-controls="kino-panel"
        aria-expanded={chat.open}
        onClick={() => chat.setOpen(true)}
        className="fixed right-4 bottom-4 z-30 grid size-16 place-items-center rounded-full bg-accent text-lg font-bold text-paper shadow-lg hover:brightness-110 focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-accent sm:right-10 sm:bottom-10"
      >
        KI
      </button>
      <KinoPanel chat={chat} />
    </>
  );
}
