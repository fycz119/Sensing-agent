"use client";

const BASE = process.env.NEXT_PUBLIC_API_BASE_URL || "http://localhost:8000";

export function getToken(): string | null {
  if (typeof window === "undefined") return null;
  return localStorage.getItem("sensing_token");
}

export function setToken(token: string, role: string) {
  localStorage.setItem("sensing_token", token);
  localStorage.setItem("sensing_role", role);
}

export function getRole(): string {
  if (typeof window === "undefined") return "";
  return localStorage.getItem("sensing_role") || "";
}

export function clearToken() {
  localStorage.removeItem("sensing_token");
  localStorage.removeItem("sensing_role");
}

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

export async function api<T = any>(path: string, options: RequestInit = {}): Promise<T> {
  const token = getToken();
  const headers: Record<string, string> = {
    "Content-Type": "application/json",
    ...(options.headers as Record<string, string>),
  };
  if (token) headers["Authorization"] = `Bearer ${token}`;
  const resp = await fetch(`${BASE}${path}`, { ...options, headers });
  if (resp.status === 401 && typeof window !== "undefined" && !path.startsWith("/api/auth")) {
    clearToken();
    window.location.href = "/login";
    throw new ApiError(401, "Session expired");
  }
  if (!resp.ok) {
    let detail = resp.statusText;
    try {
      const data = await resp.json();
      detail = typeof data.detail === "string" ? data.detail : JSON.stringify(data.detail ?? data);
    } catch {}
    throw new ApiError(resp.status, detail);
  }
  if (resp.headers.get("content-type")?.includes("text/markdown")) {
    return (await resp.text()) as unknown as T;
  }
  return resp.json();
}

export function fmtDate(iso?: string | null): string {
  if (!iso) return "—";
  const d = new Date(iso);
  return d.toLocaleString(undefined, { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" });
}

export function fmtScore(score?: number): string {
  return score != null ? score.toFixed(0) : "—";
}