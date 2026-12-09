"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";
import { api, setToken } from "@/lib/api";

export default function LoginPage() {
  const router = useRouter();
  const [mode, setMode] = useState<"login" | "register">("login");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [name, setName] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      const path = mode === "login" ? "/api/auth/login" : "/api/auth/register";
      const body = mode === "login" ? { email, password } : { email, password, display_name: name };
      const data = await api<{ access_token: string; role: string }>(path, {
        method: "POST", body: JSON.stringify(body),
      });
      setToken(data.access_token, data.role);
      router.replace("/");
    } catch (err: any) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="flex min-h-screen items-center justify-center bg-surface-dark p-4 text-slate-100">
      <div className="w-full max-w-sm">
        <div className="mb-6 text-center">
          <div className="text-3xl font-bold tracking-tight">Sensing</div>
          <div className="mt-1 text-sm text-slate-400">Global Technology & Startup Intelligence</div>
        </div>
        <form onSubmit={submit} className="card space-y-3 dark:border-slate-800">
          <h2 className="text-lg font-semibold">{mode === "login" ? "Sign in" : "Create account"}</h2>
          {mode === "register" && (
            <input className="input" placeholder="Display name" value={name} onChange={(e) => setName(e.target.value)} />
          )}
          <input className="input" type="email" required placeholder="Email" value={email} onChange={(e) => setEmail(e.target.value)} />
          <input className="input" type="password" required minLength={8} placeholder="Password (min 8 chars)" value={password} onChange={(e) => setPassword(e.target.value)} />
          {error && <p className="text-sm text-red-400">{error}</p>}
          <button className="btn-primary w-full justify-center" disabled={busy}>
            {busy ? "…" : mode === "login" ? "Sign in" : "Register"}
          </button>
          <button type="button" className="w-full text-center text-sm text-slate-400 hover:underline"
            onClick={() => setMode(mode === "login" ? "register" : "login")}>
            {mode === "login" ? "Need an account? Register" : "Have an account? Sign in"}
          </button>
        </form>
      </div>
    </div>
  );
}