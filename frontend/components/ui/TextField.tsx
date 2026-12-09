import { useId, type InputHTMLAttributes, type ReactNode } from "react";

type Props = InputHTMLAttributes<HTMLInputElement> & {
  label: string;
  error?: string | null;
  hint?: ReactNode;
  // 입력칸 오른쪽에 붙는 버튼(비밀번호 표시, 인증 요청 등)
  trailing?: ReactNode;
};

// 라벨, 입력칸, 오류 문구를 한 묶음으로 둔다. 오류는 aria-invalid와 aria-describedby로 스크린 리더에도 알린다.
export function TextField({ label, error, hint, trailing, id, className = "", ...props }: Props) {
  const autoId = useId();
  const inputId = id ?? autoId;
  const messageId = `${inputId}-message`;
  const message = error ?? hint;

  return (
    <div className="flex flex-col gap-1.5">
      <label htmlFor={inputId} className="text-sm font-bold">
        {label}
      </label>
      <div
        className={`flex h-12 items-center gap-2 rounded-lg border bg-white/60 px-4 focus-within:outline-2 focus-within:outline-accent ${
          error ? "border-accent" : "border-line"
        }`}
      >
        <input
          id={inputId}
          aria-invalid={error ? true : undefined}
          aria-describedby={message ? messageId : undefined}
          className={`min-w-0 flex-1 bg-transparent outline-none placeholder:text-ink-muted ${className}`}
          {...props}
        />
        {trailing}
      </div>
      {message && (
        <p id={messageId} className={`text-sm ${error ? "text-accent" : "text-ink-muted"}`}>
          {message}
        </p>
      )}
    </div>
  );
}
