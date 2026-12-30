import type { ButtonHTMLAttributes } from "react";
type Variant = "primary" | "secondary" | "ghost" | "danger";
const base = "inline-flex min-h-[var(--control-min-size,2.75rem)] min-w-[var(--control-min-size,2.75rem)] max-w-full items-center justify-center gap-2 rounded-[var(--radius-control)] border px-4 py-2.5 text-center text-sm font-semibold leading-5 transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--focus-ring)] disabled:opacity-50";
const styles: Record<Variant, string> = {
  primary: "border-transparent bg-[var(--accent-primary)] text-white hover:bg-[var(--accent-primary-hover)] disabled:hover:bg-[var(--accent-primary)]",
  secondary: "border-[var(--line-default)] bg-[var(--surface-raised)] text-[var(--ink-primary)] hover:bg-[var(--surface-sunken)]",
  ghost: "border-transparent text-[var(--ink-primary)] hover:bg-[var(--surface-sunken)]",
  danger: "border-[var(--status-contradicted)] text-[var(--status-contradicted)] enabled:hover:bg-[var(--status-contradicted)] enabled:hover:text-white",
};

export function buttonClassName(variant: Variant = "primary") {
  return `${base} ${styles[variant]}`;
}

export function Button({ variant = "primary", className = "", type = "button", ...props }: ButtonHTMLAttributes<HTMLButtonElement> & { variant?: Variant }) {
  return <button type={type} className={`${buttonClassName(variant)} ${className}`} {...props} />;
}
