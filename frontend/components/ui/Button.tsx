import type { ButtonHTMLAttributes } from "react";

type Variant = "primary" | "secondary" | "ghost";

const VARIANT_CLASS: Record<Variant, string> = {
  primary: "bg-accent text-paper hover:brightness-110",
  secondary: "border border-line bg-paper text-ink hover:bg-accent-soft/60",
  ghost: "text-ink hover:bg-accent-soft/60",
};

// 명세 4.3: 비활성 상태는 흐리게 보이고 눌리지 않는다. 저장 중 중복 클릭도 disabled로 막는다.
export function Button({
  variant = "primary",
  className = "",
  type = "button",
  ...props
}: ButtonHTMLAttributes<HTMLButtonElement> & { variant?: Variant }) {
  return (
    <button
      type={type}
      className={`inline-flex h-11 items-center justify-center rounded-lg px-5 font-bold transition focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent disabled:cursor-not-allowed disabled:opacity-40 ${VARIANT_CLASS[variant]} ${className}`}
      {...props}
    />
  );
}
