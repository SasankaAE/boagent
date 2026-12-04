"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";

import { Button } from "@/components/ui/button";
import { readProfile, type Profile } from "@/lib/api";
import { createBrowserSupabase } from "@/lib/supabase";

export default function AppHomePage() {
  const router = useRouter();
  const [profile, setProfile] = useState<Profile | null>(null);
  const [message, setMessage] = useState("");

  useEffect(() => {
    const supabase = createBrowserSupabase();
    void supabase.auth.getSession().then(async ({ data }) => {
      const token = data.session?.access_token;
      if (!token) {
        router.replace("/login");
        return;
      }
      try {
        const next = await readProfile(token);
        if (!next.currency_code) {
          router.replace("/app/onboarding");
          return;
        }
        setProfile(next);
      } catch (error) {
        setMessage(error instanceof Error ? error.message : "Could not load your profile.");
      }
    });
  }, [router]);

  return (
    <main className="mx-auto flex min-h-screen max-w-xl flex-col justify-center gap-6 px-6">
      <h1 className="text-3xl font-semibold tracking-tight">Your budget</h1>
      {profile ? <p>Signed in as {profile.email}. Currency {profile.currency_code}.</p> : <p>Loading…</p>}
      {message ? <p className="text-sm text-destructive">{message}</p> : null}
      <div className="flex gap-3">
        <Button nativeButton={false} render={<Link href="/app/transactions" />}>Transactions</Button>
        <Button nativeButton={false} variant="outline" render={<Link href="/app/budgets" />}>Budgets</Button>
        <Button nativeButton={false} variant="outline" render={<Link href="/app/settings" />}>Settings</Button>
        <Button nativeButton={false} variant="outline" render={<Link href="/privacy" />}>Privacy policy</Button>
      </div>
    </main>
  );
}
