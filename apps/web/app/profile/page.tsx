"use client";
import { useEffect, useState } from "react";
import { Button } from "@nyaysahayak/ui"; import { Shell, inputCls, labelCls } from "@/components/shell"; import { api, type User } from "@/lib/api";
export default function ProfilePage() {
  const [user, setUser] = useState<User | null>(null); const [name, setName] = useState(""); const [msg, setMsg] = useState(""); const [err, setErr] = useState("");
  useEffect(() => { api<{ user: User }>("/auth/me").then((r) => { setUser(r.user); setName(r.user.name); }).catch((x) => setErr(x.message)); }, []);
  async function submit(e: React.FormEvent) { e.preventDefault(); setErr(""); try { const r = await api<{ user: User }>("/auth/me", { method: "PATCH", body: JSON.stringify({ name }) }); setUser(r.user); setMsg("Profile saved."); } catch (x) { setErr(x instanceof Error ? x.message : "Save failed."); } }
  return <Shell><h1 className="font-serif text-4xl">Profile</h1>{!user && !err && <p className="mt-4 text-sm" aria-busy="true">Loading profile…</p>}
    {user && <form onSubmit={submit} className="mt-6 grid max-w-md gap-4">{err && <p role="alert" className="text-sm text-[var(--status-contradicted)]">{err}</p>}{msg && <p className="text-sm text-[var(--status-verified)]">{msg}</p>}<label className={labelCls}>Email<input className={inputCls} value={user.email} disabled /></label><label className={labelCls}>Full name<input className={inputCls} value={name} onChange={(e) => setName(e.target.value)} required /></label><Button type="submit">Save profile</Button></form>}
  </Shell>;
}
