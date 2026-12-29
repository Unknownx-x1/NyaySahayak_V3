"use client";
import Link from "next/link"; import { useRouter } from "next/navigation"; import { useState } from "react";
import { Button } from "@nyaysahayak/ui"; import { AuthCard, inputCls, labelCls } from "@/components/shell"; import { api } from "@/lib/api";
export default function LoginPage() {
  const [email, setEmail] = useState(""); const [password, setPassword] = useState(""); const [err, setErr] = useState(""); const [busy, setBusy] = useState(false); const router = useRouter();
  async function submit(e: React.FormEvent) { e.preventDefault(); setBusy(true); setErr(""); try { await api("/auth/login", { method: "POST", body: JSON.stringify({ email, password }) }); router.push("/dashboard"); } catch (x) { setErr(x instanceof Error ? x.message : "Login failed."); } finally { setBusy(false); } }
  return <AuthCard title="Sign in"><form onSubmit={submit} className="grid gap-4">
    {err && <p role="alert" className="text-sm text-[var(--status-contradicted)]">{err}</p>}
    <label className={labelCls}>Email<input className={inputCls} type="email" required value={email} onChange={(e) => setEmail(e.target.value)} autoComplete="email" /></label>
    <label className={labelCls}>Password<input className={inputCls} type="password" required value={password} onChange={(e) => setPassword(e.target.value)} autoComplete="current-password" /></label>
    <Button type="submit" disabled={busy}>{busy ? "Signing in…" : "Sign in"}</Button>
    <p className="text-sm"><Link className="underline" href="/forgot-password">Forgot password?</Link> · <Link className="underline" href="/register">Create account</Link></p></form></AuthCard>;
}
