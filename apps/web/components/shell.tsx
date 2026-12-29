"use client";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { api, type User } from "@/lib/api";
const NAV = [["01 Dashboard", "/dashboard"], ["02 Cases", "/cases"], ["03 New case", "/cases/new"], ["04 Organization", "/organization"], ["05 Profile", "/profile"], ["06 Design system", "/design-system"], ["07 Research", "/research"], ["08 Citation Lab", "/citations"]] as const;
export function Shell({ children }: { children: React.ReactNode }) {
  const [user, setUser] = useState<User | null>(null); const [err, setErr] = useState(""); const path = usePathname(); const router = useRouter();
  useEffect(() => { api<{ user: User }>("/auth/me").then((r) => setUser(r.user)).catch(() => { setErr("Session expired."); router.push("/login"); }); }, [router]);
  async function logout() { await api("/auth/logout", { method: "POST" }).catch(() => {}); router.push("/login"); }
  if (err) return <main className="p-8" role="alert">{err} <Link className="underline" href="/login">Sign in</Link></main>;
  if (!user) return <main className="p-8" aria-busy="true"><div className="h-4 w-48 animate-pulse rounded bg-[var(--surface-sunken)]" /><p className="mt-3 text-sm">Loading workspace…</p></main>;
  return <div className="flex min-h-screen">
    <aside className="hidden w-60 shrink-0 border-r border-[var(--line-default)] p-4 md:block">
      <p className="font-serif text-xl">NyaySahayak</p><p className="mt-1 truncate text-xs text-[var(--ink-secondary)]">{user.name} · {user.email}</p>
      <nav className="mt-6 grid gap-1" aria-label="Workspace">{NAV.map(([label, href]) => <Link key={href} href={href} aria-current={path === href ? "page" : undefined} className={`rounded-[var(--radius-control)] px-3 py-2 text-sm ${path === href ? "bg-[var(--surface-sunken)] font-medium text-[var(--accent-primary)]" : "hover:bg-[var(--surface-sunken)]"}`}>{label}</Link>)}</nav>
      <button onClick={logout} className="mt-8 text-sm underline">Sign out</button>
      <p className="mt-8 text-[11px] text-[var(--ink-secondary)]">AI assistance — not a substitute for professional legal judgment.</p>
    </aside>
    <main className="min-w-0 flex-1 p-4 sm:p-6"><nav className="mb-4 flex gap-3 overflow-x-auto text-sm md:hidden" aria-label="Workspace mobile">{NAV.map(([l, h]) => <Link key={h} href={h} className="whitespace-nowrap underline">{l}</Link>)}<button onClick={logout} className="underline">Sign out</button></nav>{children}</main>
  </div>;
}
export function AuthCard({ title, children }: { title: string; children: React.ReactNode }) {
  return <main className="mx-auto max-w-md px-6 py-16"><p className="text-xs font-medium uppercase tracking-widest text-[var(--accent-copper-ink)]">NyaySahayak 2.0</p><h1 className="mt-3 font-serif text-4xl">{title}</h1><div className="mt-6 rounded-[var(--radius-card)] border border-[var(--line-default)] bg-[var(--surface-raised)] p-5">{children}</div></main>;
}
export const inputCls = "w-full rounded-[var(--radius-control)] border border-[var(--line-default)] bg-[var(--surface-raised)] px-3 py-2 text-sm";
export const labelCls = "grid gap-1 text-sm font-medium";
