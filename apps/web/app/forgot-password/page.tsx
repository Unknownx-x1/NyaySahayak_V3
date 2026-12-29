"use client";
import Link from "next/link"; import { useState } from "react";
import { Button } from "@nyaysahayak/ui"; import { AuthCard, inputCls, labelCls } from "@/components/shell"; import { api } from "@/lib/api";
export default function ForgotPage() {
  const [email, setEmail] = useState(""); const [done, setDone] = useState(false); const [busy, setBusy] = useState(false);
  async function submit(e: React.FormEvent) { e.preventDefault(); setBusy(true); await api("/auth/forgot-password", { method: "POST", body: JSON.stringify({ email }) }).catch(() => {}); setDone(true); setBusy(false); }
  return <AuthCard title="Reset password">{done ? <div><p className="text-sm">If an account exists for that email, a reset link has been sent. Check your inbox.</p><p className="mt-4 text-sm"><Link className="underline" href="/reset-password">Enter reset token</Link> · <Link className="underline" href="/login">Back to sign in</Link></p></div> : <form onSubmit={submit} className="grid gap-4"><label className={labelCls}>Email<input className={inputCls} type="email" required value={email} onChange={(e) => setEmail(e.target.value)} /></label><Button type="submit" disabled={busy}>{busy ? "Sending…" : "Send reset link"}</Button></form>}</AuthCard>;
}
