"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { FormEvent, useEffect, useState } from "react";

import { Button } from "@/components/ui/button";
import { apiUrl, readProfile, updateProfile, type Profile } from "@/lib/api";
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
  const [confirmEmail, setConfirmEmail] = useState("");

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

  async function download(path: string, filename: string) {
    setMessage("");
    const response = await fetch(apiUrl(path), { headers: { Authorization: `Bearer ${token}` } });
    if (!response.ok) {
      setMessage("Could not download the export.");
      return;
    }
    const blob = await response.blob();
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = filename;
    link.click();
    URL.revokeObjectURL(url);
  }

  async function deleteAccount() {
    if (!profile) {
      return;
    }
    setMessage("");
    const response = await fetch(apiUrl("/api/v1/me"), {
      method: "DELETE",
      headers: {
        Authorization: `Bearer ${token}`,
        "Content-Type": "application/json",
      },
      body: JSON.stringify({ email: confirmEmail }),
    });
    if (response.status === 204) {
      await signOut();
      return;
    }
    const payload: unknown = await response.json().catch(() => null);
    const text =
      typeof payload === "object" && payload !== null && "message" in payload
        ? String(payload.message)
        : "Could not delete the account.";
    setMessage(text);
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
      <section className="flex flex-col gap-3">
        <h2 className="text-lg font-semibold">Export</h2>
        <Button type="button" variant="outline" onClick={() => void download("/api/v1/exports/transactions.csv", "transactions.csv")}>Transactions CSV</Button>
        <Button type="button" variant="outline" onClick={() => void download("/api/v1/exports/budgets.csv", "budgets.csv")}>Budgets CSV</Button>
        <Button type="button" variant="outline" onClick={() => void download("/api/v1/exports/goals.csv", "goals.csv")}>Goals CSV</Button>
      </section>
      <section className="flex flex-col gap-3">
        <h2 className="text-lg font-semibold">Delete account</h2>
        <p className="text-sm">Type your email to permanently delete this account. There is no payment to cancel.</p>
        <label className="flex flex-col gap-1 text-sm">
          Email confirmation
          <input className="h-9 rounded-lg border px-3" type="email" value={confirmEmail} onChange={(event) => setConfirmEmail(event.target.value)} autoComplete="off" />
        </label>
        <Button type="button" variant="outline" onClick={() => void deleteAccount()}>Delete account</Button>
      </section>
      <p className="text-sm">
        <Link className="underline" href="/privacy">Privacy policy</Link>
        {" · "}
        <button className="underline" type="button" onClick={() => void signOut()}>Log out</button>
      </p>
    </main>
  );
}
