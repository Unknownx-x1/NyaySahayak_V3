"use client";
import Link from "next/link"; import { Suspense, useState } from "react"; import { useSearchParams } from "next/navigation";
import { Button } from "@nyaysahayak/ui"; import { AuthCard, inputCls, labelCls } from "@/components/shell"; import { api } from "@/lib/api";
function Form() {
  const params = useSearchParams(); const [token, setToken] = useState(params.get("token") ?? ""); const [password, setPassword] = useState(""); const [msg, setMsg] = useState(""); const [err, setErr] = useState(""); const [busy, setBusy] = useState(false);
  async function submit(e: React.FormEvent) { e.preventDefault(); setBusy(true); setErr(""); try { await api("/auth/reset-password", { method: "POST", body: JSON.stringify({ token, password }) }); setMsg("Password reset. You can now sign in."); } catch (x) { setErr(x instanceof Error ? x.message : "Reset failed."); } finally { setBusy(false); } }
  return <form onSubmit={submit} className="grid gap-4">{err && <p role="alert" className="text-sm text-[var(--status-contradicted)]">{err}</p>}{msg && <p className="text-sm text-[var(--status-verified)]">{msg} <Link className="underline" href="/login">Sign in</Link></p>}<label className={labelCls}>Reset token<input className={inputCls} required value={token} onChange={(e) => setToken(e.target.value)} /></label><label className={labelCls}>New password<input className={inputCls} type="password" required minLength={8} value={password} onChange={(e) => setPassword(e.target.value)} autoComplete="new-password" /></label><Button type="submit" disabled={busy}>{busy ? "Resetting…" : "Reset password"}</Button></form>;
}
export default function ResetPage() { return <AuthCard title="Set new password"><Suspense fallback={<p className="text-sm">Loading…</p>}><Form /></Suspense></AuthCard>; }
