"use client";
import Link from "next/link"; import { useRouter } from "next/navigation"; import { useState } from "react";
import { Button } from "@nyaysahayak/ui"; import { AuthCard, inputCls, labelCls } from "@/components/shell"; import { api } from "@/lib/api";
export default function RegisterPage() {
  const [name, setName] = useState(""); const [email, setEmail] = useState(""); const [password, setPassword] = useState(""); const [err, setErr] = useState(""); const [busy, setBusy] = useState(false); const router = useRouter();
  async function submit(e: React.FormEvent) { e.preventDefault(); setBusy(true); setErr(""); try { await api("/auth/register", { method: "POST", body: JSON.stringify({ name, email, password }) }); router.push("/organization"); } catch (x) { setErr(x instanceof Error ? x.message : "Registration failed."); } finally { setBusy(false); } }
  return <AuthCard title="Create account"><form onSubmit={submit} className="grid gap-4">
    {err && <p role="alert" className="text-sm text-[var(--status-contradicted)]">{err}</p>}
    <label className={labelCls}>Full name<input className={inputCls} required value={name} onChange={(e) => setName(e.target.value)} autoComplete="name" /></label>
    <label className={labelCls}>Email<input className={inputCls} type="email" required value={email} onChange={(e) => setEmail(e.target.value)} autoComplete="email" /></label>
    <label className={labelCls}>Password (min 8 characters)<input className={inputCls} type="password" required minLength={8} value={password} onChange={(e) => setPassword(e.target.value)} autoComplete="new-password" /></label>
    <Button type="submit" disabled={busy}>{busy ? "Creating…" : "Create account"}</Button>
    <p className="text-sm">Already registered? <Link className="underline" href="/login">Sign in</Link></p></form></AuthCard>;
}
