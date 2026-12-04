"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";

import { RecommendationList, type Recommendation } from "@/components/recommendations";
import { Button } from "@/components/ui/button";
import { apiUrl, readProfile, type Profile } from "@/lib/api";
import { formatAmount, formatSavingsRate } from "@/lib/money";
import { createBrowserSupabase } from "@/lib/supabase";

type ReportLine = {
  category_id: number;
  name: string;
  kind: string;
  archived: boolean;
  amount_minor: number;
  budget_minor: number | null;
};

type Report = {
  currency_code: string;
  income_minor: number;
  expense_minor: number;
  balance_minor: number;
  savings_rate_bps: number;
  recommendations: Recommendation[];
  recommendations_omitted: number;
  categories: ReportLine[];
};

function currentMonth(): string {
  const now = new Date();
  return `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}`;
}

function budgetLabel(line: ReportLine, currency: string): string {
  if (line.kind !== "expense" || line.budget_minor === null) {
    return "No budget";
  }
  return formatAmount(line.budget_minor, currency);
}

export default function ReportsPage() {
  const router = useRouter();
  const [profile, setProfile] = useState<Profile | null>(null);
  const [month, setMonth] = useState(currentMonth);
  const [report, setReport] = useState<Report | null>(null);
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
        const response = await fetch(apiUrl(`/api/v1/reports/${year}/${monthNumber}`), {
          headers: { Authorization: `Bearer ${token}`, Accept: "application/json" },
        });
        if (!response.ok) {
          throw new Error("Could not load the report.");
        }
        const body = (await response.json()) as Report;
        if (!cancelled) {
          setProfile(next);
          setReport(body);
          setMessage("");
        }
      } catch (error) {
        if (!cancelled) {
          setReport(null);
          setMessage(error instanceof Error ? error.message : "Could not load the report.");
        }
      }
    });
    return () => {
      cancelled = true;
    };
  }, [router, month]);

  return (
    <main className="mx-auto flex min-h-screen max-w-xl flex-col gap-6 px-6 py-10">
      <h1 className="text-3xl font-semibold tracking-tight">Monthly report</h1>
      {profile ? <p>Signed in as {profile.email}.</p> : <p>Loading…</p>}
      <label className="flex max-w-xs flex-col gap-1 text-sm">
        Month
        <input className="h-9 rounded-lg border px-3" type="month" value={month} onChange={(event) => setMonth(event.target.value)} />
      </label>
      {report ? (
        <>
          <dl className="grid grid-cols-2 gap-4 text-sm">
            <div>
              <dt>Income</dt>
              <dd className="text-base font-medium">{formatAmount(report.income_minor, report.currency_code)}</dd>
            </div>
            <div>
              <dt>Expenses</dt>
              <dd className="text-base font-medium">{formatAmount(report.expense_minor, report.currency_code)}</dd>
            </div>
            <div>
              <dt>Balance</dt>
              <dd className="text-base font-medium">{formatAmount(report.balance_minor, report.currency_code)}</dd>
            </div>
            <div>
              <dt>Savings rate</dt>
              <dd className="text-base font-medium">{formatSavingsRate(report.savings_rate_bps)}</dd>
            </div>
          </dl>
          {report.categories.length === 0 ? (
            <p className="text-sm">No category activity for this month.</p>
          ) : (
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b text-left">
                  <th className="py-2 font-medium">Category</th>
                  <th className="py-2 font-medium">Actual</th>
                  <th className="py-2 font-medium">Budget</th>
                </tr>
              </thead>
              <tbody>
                {report.categories.map((line) => (
                  <tr key={line.category_id} className="border-b">
                    <td className="py-2">
                      {line.name}
                      {line.archived ? " (archived)" : ""}
                    </td>
                    <td className="py-2">{formatAmount(line.amount_minor, report.currency_code)}</td>
                    <td className="py-2">{budgetLabel(line, report.currency_code)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
          <RecommendationList
            items={report.recommendations}
            omitted={report.recommendations_omitted}
            currency={report.currency_code}
          />
        </>
      ) : null}
      {message ? <p className="text-sm text-destructive">{message}</p> : null}
      <Button nativeButton={false} variant="outline" render={<Link href="/app" />}>Back to dashboard</Button>
    </main>
  );
}
