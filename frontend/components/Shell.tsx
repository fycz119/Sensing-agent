"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { clearToken, getRole, getToken } from "@/lib/api";

const NAV = [
  { href: "/", label: "Dashboard", icon: "◧" },
  { href: "/discover", label: "Global Discover", icon: "🌐" },
  { href: "/research", label: "Research", icon: "🔬" },
  { href: "/topics", label: "Topics", icon: "🏷" },
  { href: "/briefings", label: "Briefings", icon: "📰" },
  { href: "/trends", label: "Weekly Trends", icon: "📈" },
  { href: "/startups", label: "Startup Radar", icon: "🚀" },
  { href: "/opportunities", label: "Opportunity Radar", icon: "💡" },
  { href: "/sources", label: "Sources", icon: "📡" },
  { href: "/notifications", label: "Notifications", icon: "🔔" },
  { href: "/settings", label: "Settings", icon: "⚙" },
];

export default function Shell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const router = useRouter();
  const [dark, setDark] = useState(true);
  const [ready, setReady] = useState(false);
  const [admin, setAdmin] = useState(false);

  useEffect(() => {
    const saved = localStorage.getItem("sensing_theme");
    const isDark = saved ? saved === "dark" : true;
    setDark(isDark);
    document.documentElement.classList.toggle("dark", isDark);
    setAdmin(getRole() === "admin");
    if (!getToken() && pathname !== "/login") {
      router.replace("/login");
    } else {
      setReady(true);
    }
  }, [pathname, router]);

  const toggleTheme = () => {
    const next = !dark;
    setDark(next);
    document.documentElement.classList.toggle("dark", next);
    localStorage.setItem("sensing_theme", next ? "dark" : "light");
  };

  if (pathname === "/login") return <>{children}</>;
  if (!ready) return <div className="flex h-screen items-center justify-center text-sm text-slate-500">Loading…</div>;

  return (
    <div className="flex min-h-screen">
      <aside className="fixed inset-y-0 left-0 hidden w-56 flex-col border-r border-slate-200 bg-panel p-3 dark:border-slate-800 dark:bg-panel-dark md:flex">
        <div className="mb-4 px-2 pt-1">
          <div className="text-lg font-bold tracking-tight">Sensing</div>
          <div className="text-xs text-slate-500">Global Intelligence</div>
        </div>
        <nav className="flex-1 space-y-0.5 overflow-y-auto">
          {NAV.map((item) => (
            <Link
              key={item.href}
              href={item.href}
              className={`flex items-center gap-2 rounded-md px-2 py-1.5 text-sm ${
                pathname === item.href || (item.href !== "/" && pathname.startsWith(item.href))
                  ? "bg-accent/10 font-medium text-accent dark:bg-accent-dark/15 dark:text-accent-dark"
                  : "text-slate-600 hover:bg-slate-200/60 dark:text-slate-400 dark:hover:bg-slate-800"
              }`}
            >
              <span className="w-5 text-center">{item.icon}</span>
              {item.label}
            </Link>
          ))}
          {admin && (
            <>
              <Link href="/sources/approval" className={`flex items-center gap-2 rounded-md px-2 py-1.5 text-sm ${pathname.startsWith("/sources/approval") ? "bg-accent/10 font-medium text-accent dark:text-accent-dark" : "text-slate-600 hover:bg-slate-200/60 dark:text-slate-400 dark:hover:bg-slate-800"}`}>
                <span className="w-5 text-center">✅</span> Source Approval
              </Link>
              <Link href="/admin" className={`flex items-center gap-2 rounded-md px-2 py-1.5 text-sm ${pathname.startsWith("/admin") ? "bg-accent/10 font-medium text-accent dark:text-accent-dark" : "text-slate-600 hover:bg-slate-200/60 dark:text-slate-400 dark:hover:bg-slate-800"}`}>
                <span className="w-5 text-center">🛡</span> Admin
              </Link>
            </>
          )}
        </nav>
        <div className="space-y-1 border-t border-slate-200 pt-2 dark:border-slate-800">
          <button onClick={toggleTheme} className="btn-ghost w-full justify-center">
            {dark ? "☀ Light" : "🌙 Dark"}
          </button>
          <button
            onClick={() => { clearToken(); router.replace("/login"); }}
            className="btn-ghost w-full justify-center"
          >
            Sign out
          </button>
        </div>
      </aside>
      <div className="flex-1 md:ml-56">
        <header className="sticky top-0 z-10 flex items-center justify-between border-b border-slate-200 bg-surface/90 px-4 py-2 backdrop-blur dark:border-slate-800 dark:bg-surface-dark/90 md:hidden">
          <span className="font-bold">Sensing</span>
          <button onClick={toggleTheme} className="btn-ghost">{dark ? "☀" : "🌙"}</button>
        </header>
        <main className="mx-auto max-w-6xl p-4 md:p-6">{children}</main>
      </div>
    </div>
  );
}