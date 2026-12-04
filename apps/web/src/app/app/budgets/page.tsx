"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { FormEvent, useEffect, useState } from "react";

import { Button } from "@/components/ui/button";
import { apiUrl, readProfile, type Profile } from "@/lib/api";
import { formatAmount, parseMinorUnits } from "@/lib/money";
import { createBrowserSupabase } from "@/lib/supabase";

type BudgetItem = {
  category_id: number;
  category_name: string;
  budget_amount_minor: number | null;
  spent_minor: number;
};

async function send(token: string, path: string, method: string, body?: unknown): Promise<Response> {
  const headers = new Headers();
  headers.set("Authorization", `Bearer ${token}`);
  headers.set("Accept", "application/json");
  if (body !== undefined) {
    headers.set("Content-Type", "application/json");
  }
  return fetch(apiUrl(path), {
    method,
    headers,
    body: body === undefined ? undefined : JSON.stringify(body),
  });
}

export default function BudgetsPage() {
  const router = useRouter();
  const [token, setToken] = useState("");
  const [profile, setProfile] = useState<Profile | null>(null);
  const [month, setMonth] = useState("2026-12");
  const [items, setItems] = useState<BudgetItem[]>([]);
  const [drafts, setDrafts] = useState<Record<number, string>>({});
  const [message, setMessage] = useState("");

  useEffect(() => {
    let cancelled = false;
    void createBrowserSupabase().auth.getSession().then(async ({ data }) => {
      const access = data.session?.access_token;
      if (!access) {
        router.replace("/login");
        return;
      }
      const next = await readProfile(access);
      if (!next.currency_code) {
        router.replace("/app/onboarding");
        return;
      }
      if (cancelled) {
        return;
      }
      setToken(access);
      setProfile(next);
      const [year, monthNumber] = month.split("-").map(Number);
      const response = await send(access, `/api/v1/budgets?year=${year}&month=${monthNumber}`, "GET");
      const body = (await response.json()) as { items: BudgetItem[] };
      if (!cancelled) {
        setItems(body.items);
      }
    });
    return () => {
      cancelled = true;
    };
  }, [router, month]);

  async function save(event: FormEvent, item: BudgetItem) {
    event.preventDefault();
    if (!profile?.currency_code) {
      return;
    }
    const amount = parseMinorUnits(drafts[item.category_id] ?? "");
    if (amount === null) {
      setMessage("Enter an amount with at most two decimal places.");
      return;
    }
    const [year, monthNumber] = month.split("-");
    const response = await send(token, "/api/v1/budgets", "PUT", {
      category_id: item.category_id,
      year: Number(year),
      month: Number(monthNumber),
      amount_minor: amount,
      currency_code: profile.currency_code,
    });
    if (!response.ok) {
      const body = (await response.json()) as { message?: string };
      setMessage(body.message ?? "Could not save the budget.");
      return;
    }
    setMessage("");
    const saved = (await response.json()) as { budget_amount_minor: number; spent_minor: number };
    setItems((current) =>
      current.map((row) =>
        row.category_id === item.category_id
          ? { ...row, budget_amount_minor: saved.budget_amount_minor, spent_minor: saved.spent_minor }
          : row,
      ),
    );
  }

  async function removeBudget(item: BudgetItem) {
    const [year, monthNumber] = month.split("-");
    const response = await send(
      token,
      `/api/v1/budgets?category_id=${item.category_id}&year=${year}&month=${monthNumber}`,
      "DELETE",
    );
    if (!response.ok) {
      setMessage("Could not remove the budget.");
      return;
    }
    setMessage("");
    setItems((current) =>
      current.map((row) => (row.category_id === item.category_id ? { ...row, budget_amount_minor: null } : row)),
    );
  }

  const currency = profile?.currency_code ?? "";

  return (
    <main className="mx-auto flex min-h-screen max-w-3xl flex-col gap-8 px-6 py-10">
      <div className="flex items-center justify-between">
        <h1 className="text-3xl font-semibold tracking-tight">Budgets</h1>
        <Link className="text-sm underline" href="/app">Back</Link>
      </div>
      <label className="flex max-w-xs flex-col gap-1 text-sm">
        Month
        <input className="h-9 rounded-lg border px-3" type="month" value={month} onChange={(event) => setMonth(event.target.value)} />
      </label>
      <ul className="flex flex-col gap-4">
        {items.map((item) => {
          const remaining = item.budget_amount_minor === null ? null : item.budget_amount_minor - item.spent_minor;
          return (
            <li key={item.category_id} className="grid gap-2 border-b pb-4">
              <div className="flex items-baseline justify-between gap-3">
                <span className="font-medium">{item.category_name}</span>
                <span className="text-sm">
                  Spent {currency ? formatAmount(item.spent_minor, currency) : item.spent_minor}
                  {" · "}
                  Budget {item.budget_amount_minor === null || !currency ? "No budget" : formatAmount(item.budget_amount_minor, currency)}
                  {remaining !== null && currency ? ` · Left ${formatAmount(remaining, currency)}` : ""}
                </span>
              </div>
              <form className="flex gap-3" onSubmit={(event) => void save(event, item)}>
                <input
                  className="h-9 flex-1 rounded-lg border px-3"
                  inputMode="decimal"
                  placeholder="0.00"
                  value={drafts[item.category_id] ?? ""}
                  onChange={(event) => setDrafts((current) => ({ ...current, [item.category_id]: event.target.value }))}
                  required
                />
                <Button type="submit">Save</Button>
                {item.budget_amount_minor !== null ? (
                  <Button type="button" variant="outline" onClick={() => void removeBudget(item)}>
                    Remove budget
                  </Button>
                ) : null}
              </form>
            </li>
          );
        })}
      </ul>
      {message ? <p className="text-sm text-destructive">{message}</p> : null}
    </main>
  );
}
