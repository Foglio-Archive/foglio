"use client";

import { createContext, useCallback, useContext, useState, type ReactNode } from "react";

type ToastItem = { id: number; message: string; tone: "info" | "error" };

const ToastContext = createContext<((message: string, tone?: ToastItem["tone"]) => void) | null>(null);

const DURATION_MS = 3000;

// 명세 4.3: 저장, 등록, 해제, 실패 결과를 짧게 알린다. 스크린 리더가 읽도록 aria-live 영역에 둔다.
export function ToastProvider({ children }: { children: ReactNode }) {
  const [items, setItems] = useState<ToastItem[]>([]);

  const show = useCallback((message: string, tone: ToastItem["tone"] = "info") => {
    const id = Date.now() + Math.random();
    setItems((prev) => [...prev, { id, message, tone }]);
    setTimeout(() => setItems((prev) => prev.filter((item) => item.id !== id)), DURATION_MS);
  }, []);

  return (
    <ToastContext value={show}>
      {children}
      <div aria-live="polite" className="pointer-events-none fixed bottom-10 left-1/2 z-50 flex -translate-x-1/2 flex-col items-center gap-2">
        {items.map((item) => (
          <p
            key={item.id}
            role={item.tone === "error" ? "alert" : "status"}
            className={
              item.tone === "error"
                ? "rounded-full bg-accent px-6 py-3 text-paper shadow-lg"
                : "rounded-full bg-ink px-6 py-3 text-paper shadow-lg"
            }
          >
            {item.message}
          </p>
        ))}
      </div>
    </ToastContext>
  );
}

export function useToast() {
  const show = useContext(ToastContext);
  if (!show) throw new Error("useToast는 ToastProvider 안에서만 쓸 수 있다.");
  return show;
}
