"use client";

import { useEffect, useState } from "react";
import { useApi, Loading, ErrorBox, PageTitle } from "@/components/ui";
import { api } from "@/lib/api";

export default function SettingsPage() {
  const me = useApi<any>("/api/auth/me");
  const prefs = useApi<any>("/api/notifications/preferences");
  const [form, setForm] = useState<any>(null);
  const [profile, setProfile] = useState({ display_name: "", timezone: "", language: "en" });
  const [msg, setMsg] = useState("");

  useEffect(() => {
    if (prefs.data) setForm(prefs.data);
  }, [prefs.data]);
  useEffect(() => {
    if (me.data) setProfile({ display_name: me.data.display_name, timezone: me.data.timezone, language: me.data.language });
  }, [me.data]);

  const savePrefs = async (e: React.FormEvent) => {
    e.preventDefault();
    setMsg("");
    try {
      await api("/api/notifications/preferences", { method: "PUT", body: JSON.stringify(form) });
      setMsg("Notification preferences saved ✓");
    } catch (err: any) { setMsg(err.message); }
  };

  const saveProfile = async (e: React.FormEvent) => {
    e.preventDefault();
    setMsg("");
    try {
      await api("/api/auth/me", { method: "PATCH", body: JSON.stringify(profile) });
      setMsg("Profile saved ✓");
    } catch (err: any) { setMsg(err.message); }
  };

  if (me.loading || prefs.loading || !form) return <Loading />;
  if (me.error) return <ErrorBox message={me.error} />;

  return (
    <div>
      <PageTitle title="Settings" subtitle="Profile, timezone and notification preferences" />
      {msg && <div className="card mb-3 text-sm text-emerald-600 dark:text-emerald-400">{msg}</div>}
      <div className="grid gap-4 lg:grid-cols-2">
        <form onSubmit={saveProfile} className="card space-y-3">
          <h2 className="font-semibold">Profile</h2>
          <div className="text-xs text-slate-500">{me.data.email} · role: {me.data.role}</div>
          <label className="block text-sm">Display name
            <input className="input mt-1" value={profile.display_name}
                   onChange={(e) => setProfile({ ...profile, display_name: e.target.value })} />
          </label>
          <label className="block text-sm">Timezone (IANA)
            <input className="input mt-1" placeholder="UTC / Asia/Shanghai / America/New_York"
                   value={profile.timezone} onChange={(e) => setProfile({ ...profile, timezone: e.target.value })} />
          </label>
          <label className="block text-sm">Language
            <select className="input mt-1" value={profile.language}
                    onChange={(e) => setProfile({ ...profile, language: e.target.value })}>
              <option value="en">English</option>
              <option value="zh">中文</option>
              <option value="ja">日本語</option>
            </select>
          </label>
          <button className="btn-primary">Save profile</button>
        </form>

        <form onSubmit={savePrefs} className="card space-y-3">
          <h2 className="font-semibold">Notifications</h2>
          {[["daily_briefing", "Daily briefing"], ["weekly_report", "Weekly report"], ["event_alerts", "Important event alerts"]].map(([key, label]) => (
            <label key={key} className="flex items-center gap-2 text-sm">
              <input type="checkbox" checked={form[key]} onChange={(e) => setForm({ ...form, [key]: e.target.checked })} />
              {label}
            </label>
          ))}
          <label className="block text-sm">Alert minimum importance
            <input type="number" min={0} max={100} className="input mt-1" value={form.event_alert_min_score}
                   onChange={(e) => setForm({ ...form, event_alert_min_score: Number(e.target.value) })} />
          </label>
          <div className="border-t border-slate-200 pt-3 dark:border-slate-800">
            <label className="flex items-center gap-2 text-sm">
              <input type="checkbox" checked={form.email_enabled} onChange={(e) => setForm({ ...form, email_enabled: e.target.checked })} />
              Email delivery (requires SMTP configuration on the server)
            </label>
            {form.email_enabled && (
              <input className="input mt-2" type="email" placeholder="Email address" value={form.email_address}
                     onChange={(e) => setForm({ ...form, email_address: e.target.value })} />
            )}
          </div>
          <button className="btn-primary">Save preferences</button>
        </form>
      </div>
    </div>
  );
}