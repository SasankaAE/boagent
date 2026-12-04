"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { FormEvent, useEffect, useState } from "react";

import { Button } from "@/components/ui/button";
import { readProfile, updateProfile, type Profile } from "@/lib/api";
import type { CurrencyCode } from "@/lib/currency";
import { createBrowserSupabase } from "@/lib/supabase";

export default function SettingsPage() {
  const router = useRouter();
  const [token, setToken] = useState("");
  const [profile, setProfile] = useState<Profile | null>(null);
  const [displayName, setDisplayName] = useState("");
  const [timeZone, setTimeZone] = useState("UTC");
  const [currency, setCurrency] = useState<CurrencyCode>("USD");
  const [target, setTarget] = useState(20);
  const [message, setMessage] = useState("");

  useEffect(() => {
    void createBrowserSupabase().auth.getSession().then(async ({ data }) => {
      const access = data.session?.access_token;
      if (!access) {
        router.replace("/login");
        return;
      }
      setToken(access);
      const next = await readProfile(access);
      if (!next.currency_code) {
        router.replace("/app/onboarding");
        return;
      }
      setProfile(next);
      setDisplayName(next.display_name);
      setTimeZone(next.timezone);
      setCurrency(next.currency_code);
      setTarget(next.savings_target_percent);
    });
  }, [router]);

  async function onSubmit(event: FormEvent) {
    event.preventDefault();
    setMessage("");
    try {
      const next = await updateProfile(token, {
        display_name: displayName,
        timezone: timeZone,
        currency_code: currency,
        savings_target_percent: target,
      });
      setProfile(next);
      setMessage("Saved.");
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "Could not save settings.");
    }
  }

  async function signOut() {
    await createBrowserSupabase().auth.signOut();
    router.push("/login");
  }

  return (
    <main className="mx-auto flex min-h-screen max-w-md flex-col justify-center gap-6 px-6">
      <h1 className="text-3xl font-semibold tracking-tight">Settings</h1>
      {profile ? (
        <p className="text-sm">Current plan: {profile.plan === "pro" ? "Pro" : "Free"}. Email: {profile.email}.</p>
      ) : (
        <p>Loading…</p>
      )}
      <form className="flex flex-col gap-4" onSubmit={onSubmit}>
        <label className="flex flex-col gap-1 text-sm">
          Display name
          <input className="h-9 rounded-lg border px-3" value={displayName} onChange={(event) => setDisplayName(event.target.value)} />
        </label>
        <label className="flex flex-col gap-1 text-sm">
          Timezone
          <input className="h-9 rounded-lg border px-3" value={timeZone} onChange={(event) => setTimeZone(event.target.value)} required />
        </label>
        <label className="flex flex-col gap-1 text-sm">
          Currency
          <select className="h-9 rounded-lg border px-3" value={currency} disabled={profile?.currency_locked} onChange={(event) => setCurrency(event.target.value as CurrencyCode)}>
            <option value="LKR">LKR</option>
            <option value="USD">USD</option>
          </select>
        </label>
        {profile?.currency_locked ? <p className="text-sm">Currency is locked.</p> : null}
        <label className="flex flex-col gap-1 text-sm">
          Savings target percent
          <input className="h-9 rounded-lg border px-3" type="number" min={0} max={80} value={target} onChange={(event) => setTarget(Number(event.target.value))} />
        </label>
        {message ? <p className="text-sm">{message}</p> : null}
        <Button type="submit">Save</Button>
      </form>
      <p className="text-sm">
        <Link className="underline" href="/privacy">Privacy policy</Link>
        {" · "}
        <button className="underline" type="button" onClick={() => void signOut()}>Log out</button>
      </p>
    </main>
  );
}
