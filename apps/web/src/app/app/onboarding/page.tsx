"use client";

import { useRouter } from "next/navigation";
import { FormEvent, useEffect, useState } from "react";

import { Button } from "@/components/ui/button";
import { readProfile, updateProfile } from "@/lib/api";
import { currencyAfterTimezoneChange, detectedTimeZone, suggestCurrency, type CurrencyCode } from "@/lib/currency";
import { createBrowserSupabase } from "@/lib/supabase";

export default function OnboardingPage() {
  const router = useRouter();
  const [token, setToken] = useState("");
  const [timeZone, setTimeZone] = useState("UTC");
  const [currency, setCurrency] = useState<CurrencyCode>("USD");
  const [currencyTouched, setCurrencyTouched] = useState(false);
  const [message, setMessage] = useState("");

  useEffect(() => {
    const detected = detectedTimeZone();
    setTimeZone(detected);
    setCurrency(suggestCurrency(detected));
    void createBrowserSupabase().auth.getSession().then(async ({ data }) => {
      const access = data.session?.access_token;
      if (!access) {
        router.replace("/login");
        return;
      }
      setToken(access);
      const profile = await readProfile(access);
      if (profile.currency_code) {
        router.replace("/app");
      }
    });
  }, [router]);

  function changeTimeZone(value: string) {
    setTimeZone(value);
    setCurrency((current) => currencyAfterTimezoneChange(value, current, currencyTouched));
  }

  async function onSubmit(event: FormEvent) {
    event.preventDefault();
    setMessage("");
    try {
      await updateProfile(token, { timezone: timeZone, currency_code: currency });
      router.push("/app");
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "Could not save your profile.");
    }
  }

  return (
    <main className="mx-auto flex min-h-screen max-w-md flex-col justify-center gap-6 px-6">
      <h1 className="text-3xl font-semibold tracking-tight">Choose currency</h1>
      <p className="text-sm leading-6">One currency for this account. It locks after the first transaction, budget, or goal.</p>
      <form className="flex flex-col gap-4" onSubmit={onSubmit}>
        <label className="flex flex-col gap-1 text-sm">
          Timezone
          <input className="h-9 rounded-lg border px-3" value={timeZone} onChange={(event) => changeTimeZone(event.target.value)} required />
        </label>
        <label className="flex flex-col gap-1 text-sm">
          Currency
          <select
            className="h-9 rounded-lg border px-3"
            value={currency}
            onChange={(event) => {
              setCurrencyTouched(true);
              setCurrency(event.target.value as CurrencyCode);
            }}
          >
            <option value="LKR">LKR</option>
            <option value="USD">USD</option>
          </select>
        </label>
        {message ? <p className="text-sm text-destructive">{message}</p> : null}
        <Button type="submit">Continue</Button>
      </form>
    </main>
  );
}
