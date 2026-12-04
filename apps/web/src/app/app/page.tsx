"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";

import { RecommendationList, type Recommendation } from "@/components/recommendations";
import { Button } from "@/components/ui/button";
import { apiUrl, readProfile, type Profile } from "@/lib/api";
import { formatAmount, formatSavingsRate } from "@/lib/money";
import { createBrowserSupabase } from "@/lib/supabase";

type GoalProgress = {
  id: number;
  name: string;
  target_amount_minor: number;
  saved_amount_minor: number;
  progress_bps: number;
  remaining_minor: number;
  above_target_minor: number;
};

type Dashboard = {
  currency_code: string;
  income_minor: number;
  expense_minor: number;
  balance_minor: number;
  savings_rate_bps: number;
  recommendations: Recommendation[];
  recommendations_omitted: number;
  goals: GoalProgress[];
};

function currentMonth(): string {
  const now = new Date();
  return `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}`;
}

export default function AppHomePage() {
  const router = useRouter();
  const [profile, setProfile] = useState<Profile | null>(null);
  const [month, setMonth] = useState(currentMonth);
  const [dashboard, setDashboard] = useState<Dashboard | null>(null);
  const [message, setMessage] = useState("");

  useEffect(() => {
    let cancelled = false;
    void createBrowserSupabase().auth.getSession().then(async ({ data }) => {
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
        const [year, monthNumber] = month.split("-");
        const response = await fetch(apiUrl(`/api/v1/dashboard?year=${year}&month=${monthNumber}`), {
          headers: { Authorization: `Bearer ${token}`, Accept: "application/json" },
        });
        if (!response.ok) {
          throw new Error("Could not load the dashboard.");
        }
        const body = (await response.json()) as Dashboard;
        if (!cancelled) {
          setProfile(next);
          setDashboard(body);
        }
      } catch (error) {
        if (!cancelled) {
          setMessage(error instanceof Error ? error.message : "Could not load your profile.");
        }
      }
    });
    return () => {
      cancelled = true;
    };
  }, [router, month]);

  return (
    <main className="mx-auto flex min-h-screen max-w-xl flex-col justify-center gap-6 px-6">
      <h1 className="text-3xl font-semibold tracking-tight">Your budget</h1>
      {profile ? <p>Signed in as {profile.email}. Currency {profile.currency_code}.</p> : <p>Loading…</p>}
      <label className="flex max-w-xs flex-col gap-1 text-sm">
        Month
        <input className="h-9 rounded-lg border px-3" type="month" value={month} onChange={(event) => setMonth(event.target.value)} />
      </label>
      {dashboard ? (
        <dl className="grid grid-cols-2 gap-4 text-sm">
          <div>
            <dt>Income</dt>
            <dd className="text-base font-medium">{formatAmount(dashboard.income_minor, dashboard.currency_code)}</dd>
          </div>
          <div>
            <dt>Expenses</dt>
            <dd className="text-base font-medium">{formatAmount(dashboard.expense_minor, dashboard.currency_code)}</dd>
          </div>
          <div>
            <dt>Balance</dt>
            <dd className="text-base font-medium">{formatAmount(dashboard.balance_minor, dashboard.currency_code)}</dd>
          </div>
          <div>
            <dt>Savings rate</dt>
            <dd className="text-base font-medium">{formatSavingsRate(dashboard.savings_rate_bps)}</dd>
          </div>
        </dl>
      ) : null}
      {dashboard && dashboard.goals.length === 0 ? <p className="text-sm">No active savings goals.</p> : null}
      {dashboard && dashboard.goals.length > 0 ? (
        <ul className="flex flex-col gap-3 text-sm">
          {dashboard.goals.map((goal) => (
            <li key={goal.id} className="rounded-lg border p-3">
              <p className="font-medium">{goal.name}</p>
              <p>
                {formatAmount(goal.saved_amount_minor, dashboard.currency_code)} saved of{" "}
                {formatAmount(goal.target_amount_minor, dashboard.currency_code)} · {formatSavingsRate(goal.progress_bps)}
              </p>
              {goal.above_target_minor > 0 ? (
                <p>{formatAmount(goal.above_target_minor, dashboard.currency_code)} above the target.</p>
              ) : (
                <p>{formatAmount(goal.remaining_minor, dashboard.currency_code)} still to save.</p>
              )}
            </li>
          ))}
        </ul>
      ) : null}
      {dashboard ? (
        <RecommendationList
          items={dashboard.recommendations}
          omitted={dashboard.recommendations_omitted}
          currency={dashboard.currency_code}
        />
      ) : null}
      {message ? <p className="text-sm text-destructive">{message}</p> : null}
      <div className="flex flex-wrap gap-3">
        <Button nativeButton={false} render={<Link href="/app/transactions" />}>Transactions</Button>
        <Button nativeButton={false} variant="outline" render={<Link href="/app/budgets" />}>Budgets</Button>
        <Button nativeButton={false} variant="outline" render={<Link href="/app/reports" />}>Reports</Button>
        <Button nativeButton={false} variant="outline" render={<Link href="/app/goals" />}>Goals</Button>
        <Button nativeButton={false} variant="outline" render={<Link href="/app/settings" />}>Settings</Button>
        <Button nativeButton={false} variant="outline" render={<Link href="/privacy" />}>Privacy policy</Button>
      </div>
    </main>
  );
}
