import type { ButtonHTMLAttributes } from "react";
type Variant = "primary" | "secondary" | "ghost" | "danger";
const styles: Record<Variant, string> = {
  primary: "bg-[var(--accent-primary)] text-white hover:bg-[var(--accent-primary-hover)]",
  secondary: "border border-[var(--line-default)] bg-[var(--surface-raised)] text-[var(--ink-primary)]",
  ghost: "text-[var(--ink-primary)] hover:bg-[var(--surface-sunken)]",
  danger: "bg-[var(--status-contradicted)] text-white",
};
export function Button({ variant = "primary", className = "", ...props }: ButtonHTMLAttributes<HTMLButtonElement> & { variant?: Variant }) {
  return <button className={`inline-flex min-h-11 items-center justify-center rounded-[var(--radius-control)] px-4 text-sm font-medium focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--focus-ring)] disabled:opacity-50 ${styles[variant]} ${className}`} {...props} />;
}
