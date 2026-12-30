"use client";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { Button } from "@nyaysahayak/ui";
import { api, type User } from "@/lib/api";
const NAV = [["Dashboard", "/dashboard"], ["Cases", "/cases"], ["New case", "/cases/new"], ["Organization", "/organization"], ["Research", "/research"], ["Citation Lab", "/citations"], ["Profile", "/profile"], ["Design system", "/design-system"]] as const;

function WorkspaceNav({ path, mobile = false }: { path: string; mobile?: boolean }) {
  const active = NAV.find(([, href]) => href === path)?.[1] ?? NAV.find(([, href]) => path.startsWith(href + "/"))?.[1];
  return <nav aria-label={mobile ? "Workspace mobile" : "Workspace"} className={mobile ? "flex gap-1 overflow-x-auto p-1" : "grid gap-1"}>
    {NAV.map(([label, href]) => <Link key={href} href={href} aria-current={active === href ? "page" : undefined}
      className={`inline-flex min-h-[var(--control-min-size)] items-center whitespace-nowrap rounded-[var(--radius-control)] px-3 text-sm ${active === href ? "bg-[var(--surface-sunken)] font-semibold text-[var(--accent-primary)]" : "text-[var(--ink-secondary)] hover:bg-[var(--surface-sunken)] hover:text-[var(--ink-primary)]"}`}>
      {label}
    </Link>)}
  </nav>;
}
export function Shell({ children }: { children: React.ReactNode }) {
  const [user, setUser] = useState<User | null>(null); const [err, setErr] = useState(""); const path = usePathname(); const router = useRouter();
  useEffect(() => { api<{ user: User }>("/auth/me").then((r) => setUser(r.user)).catch(() => { setErr("Session expired."); router.push("/login"); }); }, [router]);
  async function logout() { await api("/auth/logout", { method: "POST" }).catch(() => {}); router.push("/login"); }
  if (err) return <main className="p-8" role="alert">{err} <Link className="underline" href="/login">Sign in</Link></main>;
  if (!user) return <main className="p-8" aria-busy="true"><div className="h-4 w-48 animate-pulse rounded bg-[var(--surface-sunken)]" /><p className="mt-3 text-sm">Loading workspace…</p></main>;
  return <div className="flex min-h-screen">
    <aside className="sticky top-0 hidden h-dvh w-56 shrink-0 self-start overflow-y-auto border-r border-[var(--line-default)] bg-[var(--surface-raised)] p-4 md:block lg:w-60">
      <Link href="/dashboard" className="inline-flex min-h-[var(--control-min-size)] items-center px-2 font-serif text-2xl">NyaySahayak</Link>
      <div className="mb-5 border-b border-[var(--line-default)] px-2 pb-4">
        <p className="truncate text-sm font-medium">{user.name}</p>
        <p className="truncate text-xs text-[var(--ink-secondary)]" title={user.email}>{user.email}</p>
      </div>
      <WorkspaceNav path={path} />
      <Button variant="secondary" onClick={logout} className="mt-5 w-full">Sign out</Button>
      <p className="mt-5 px-2 text-xs leading-5 text-[var(--ink-secondary)]">AI assistance — not a substitute for professional legal judgment.</p>
    </aside>
    <main className="mx-auto w-full min-w-0 max-w-[96rem] flex-1 p-4 sm:p-6 lg:p-8">
      <header className="mb-5 rounded-[var(--radius-card)] border border-[var(--line-default)] bg-[var(--surface-raised)] p-2 md:hidden">
        <div className="flex items-center justify-between gap-3 px-2">
          <Link href="/dashboard" className="inline-flex min-h-[var(--control-min-size)] items-center font-serif text-2xl">NyaySahayak</Link>
          <Button variant="ghost" onClick={logout}>Sign out</Button>
        </div>
        <WorkspaceNav path={path} mobile />
      </header>
      {children}
    </main>
  </div>;
}
export function AuthCard({ title, children }: { title: string; children: React.ReactNode }) {
  return <main className="mx-auto max-w-md px-6 py-16"><p className="text-xs font-medium uppercase tracking-widest text-[var(--accent-copper-ink)]">NyaySahayak 2.0</p><h1 className="mt-3 font-serif text-4xl">{title}</h1><div className="mt-6 rounded-[var(--radius-card)] border border-[var(--line-default)] bg-[var(--surface-raised)] p-5">{children}</div></main>;
}
export const inputCls = "min-h-[var(--control-min-size)] w-full min-w-0 rounded-[var(--radius-control)] border border-[var(--line-default)] bg-[var(--surface-raised)] px-3 py-2.5 text-base leading-5 sm:text-sm disabled:bg-[var(--surface-sunken)]";
export const labelCls = "grid min-w-0 gap-1.5 text-sm font-medium";
