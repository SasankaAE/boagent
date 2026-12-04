"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { FormEvent, useEffect, useState } from "react";

import { Button } from "@/components/ui/button";
import { profileRequest, readProfile, type Profile } from "@/lib/api";
import { formatAmount } from "@/lib/money";
import { createBrowserSupabase } from "@/lib/supabase";

type Category = {
  id: number;
  name: string;
  kind: string;
  is_discretionary: boolean;
  archived_at: string | null;
};

type Transaction = {
  id: number;
  category_id: number;
  category_name: string;
  kind: string;
  amount_minor: number;
  currency_code: string;
  occurred_on: string;
  note: string;
};

async function send(token: string, path: string, method: string, body?: unknown): Promise<Response> {
  const request = profileRequest(path, token, body);
  return fetch(new Request(request, { method }));
}

async function loadMonth(access: string, selectedMonth: string): Promise<{ categories: Category[]; transactions: Transaction[] }> {
  const [year, monthNumber] = selectedMonth.split("-").map(Number);
  const categoryResponse = await send(access, "/api/v1/categories", "GET");
  const categoryBody = (await categoryResponse.json()) as { categories: Category[] };
  const txResponse = await send(access, `/api/v1/transactions?year=${year}&month=${monthNumber}`, "GET");
  const txBody = (await txResponse.json()) as { items: Transaction[] };
  return { categories: categoryBody.categories, transactions: txBody.items };
}

export default function TransactionsPage() {
  const router = useRouter();
  const [token, setToken] = useState("");
  const [profile, setProfile] = useState<Profile | null>(null);
  const [categories, setCategories] = useState<Category[]>([]);
  const [transactions, setTransactions] = useState<Transaction[]>([]);
  const [month, setMonth] = useState("2026-12");
  const [categoryId, setCategoryId] = useState(0);
  const [amount, setAmount] = useState("");
  const [note, setNote] = useState("");
  const [categoryName, setCategoryName] = useState("");
  const [discretionary, setDiscretionary] = useState(true);
  const [message, setMessage] = useState("");

  function showMonth(result: { categories: Category[]; transactions: Transaction[] }) {
    setCategories(result.categories);
    setCategoryId((current) => (current === 0 && result.categories[0] ? result.categories[0].id : current));
    setTransactions(result.transactions);
  }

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
      const result = await loadMonth(access, month);
      if (cancelled) {
        return;
      }
      setToken(access);
      setProfile(next);
      setCategories(result.categories);
      setCategoryId((current) => (current === 0 && result.categories[0] ? result.categories[0].id : current));
      setTransactions(result.transactions);
    });
    return () => {
      cancelled = true;
    };
  }, [router, month]);

  async function refresh() {
    showMonth(await loadMonth(token, month));
  }

  async function addTransaction(event: FormEvent) {
    event.preventDefault();
    const category = categories.find((item) => item.id === categoryId);
    if (!category || !profile?.currency_code) {
      return;
    }
    const [whole, fraction = ""] = amount.split(".");
    const minor = Number(whole) * 100 + Number((fraction + "00").slice(0, 2));
    const response = await send(token, "/api/v1/transactions", "POST", {
      category_id: category.id,
      kind: category.kind,
      amount_minor: minor,
      occurred_on: `${month}-01`,
      note,
      currency_code: profile.currency_code,
    });
    if (!response.ok) {
      const body = (await response.json()) as { message?: string };
      setMessage(body.message ?? "Could not save the transaction.");
      return;
    }
    setAmount("");
    setNote("");
    setMessage("");
    await refresh();
  }

  async function addCategory(event: FormEvent) {
    event.preventDefault();
    const response = await send(token, "/api/v1/categories", "POST", {
      name: categoryName,
      kind: "expense",
      is_discretionary: discretionary,
    });
    if (!response.ok) {
      const body = (await response.json()) as { message?: string };
      setMessage(body.message ?? "Could not save the category.");
      return;
    }
    setCategoryName("");
    await refresh();
  }

  async function renameCategory(id: number, name: string) {
    const response = await send(token, `/api/v1/categories/${id}`, "PATCH", { name });
    if (!response.ok) {
      const body = (await response.json()) as { message?: string };
      setMessage(body.message ?? "Could not rename the category.");
      return;
    }
    setMessage("");
    await refresh();
  }

  async function archiveCategory(id: number) {
    await send(token, `/api/v1/categories/${id}`, "PATCH", { archived: true });
    await refresh();
  }

  return (
    <main className="mx-auto flex min-h-screen max-w-3xl flex-col gap-8 px-6 py-10">
      <div className="flex items-center justify-between">
        <h1 className="text-3xl font-semibold tracking-tight">Transactions</h1>
        <Link className="text-sm underline" href="/app">Back</Link>
      </div>
      <label className="flex max-w-xs flex-col gap-1 text-sm">
        Month
        <input className="h-9 rounded-lg border px-3" type="month" value={month} onChange={(event) => setMonth(event.target.value)} />
      </label>
      <ul className="flex flex-col gap-2">
        {transactions.map((item) => (
          <li key={item.id} className="flex justify-between border-b py-2 text-sm">
            <span>{item.occurred_on} · {item.category_name}{item.note ? ` · ${item.note}` : ""}</span>
            <span>{formatAmount(item.kind === "expense" ? -item.amount_minor : item.amount_minor, item.currency_code)}</span>
          </li>
        ))}
        {transactions.length === 0 ? <li className="text-sm">No transactions this month.</li> : null}
      </ul>
      <form className="grid gap-3 sm:grid-cols-2" onSubmit={addTransaction}>
        <select className="h-9 rounded-lg border px-3" value={categoryId} onChange={(event) => setCategoryId(Number(event.target.value))}>
          {categories.map((item) => (
            <option key={item.id} value={item.id}>{item.name} ({item.kind})</option>
          ))}
        </select>
        <input className="h-9 rounded-lg border px-3" inputMode="decimal" placeholder="Amount" value={amount} onChange={(event) => setAmount(event.target.value)} required />
        <input className="h-9 rounded-lg border px-3 sm:col-span-2" placeholder="Note" value={note} onChange={(event) => setNote(event.target.value)} />
        <Button type="submit">Add transaction</Button>
      </form>
      <section className="flex flex-col gap-3">
        <h2 className="text-lg font-medium">Categories</h2>
        <ul className="flex flex-col gap-2 text-sm">
          {categories.map((item) => (
            <li key={item.id} className="flex items-center justify-between gap-3">
              <span>{item.name} · {item.kind}{item.is_discretionary ? " · discretionary" : ""}</span>
              <span className="flex gap-3">
                <button
                  className="underline"
                  type="button"
                  onClick={() => {
                    const next = window.prompt("Category name", item.name);
                    if (next) {
                      void renameCategory(item.id, next);
                    }
                  }}
                >
                  Rename
                </button>
                <button className="underline" type="button" onClick={() => void archiveCategory(item.id)}>Archive</button>
              </span>
            </li>
          ))}
        </ul>
        <form className="flex gap-3" onSubmit={addCategory}>
          <input className="h-9 flex-1 rounded-lg border px-3" placeholder="New expense category" value={categoryName} onChange={(event) => setCategoryName(event.target.value)} required />
          <label className="flex items-center gap-2 text-sm">
            <input type="checkbox" checked={discretionary} onChange={(event) => setDiscretionary(event.target.checked)} />
            Discretionary
          </label>
          <Button type="submit">Add category</Button>
        </form>
      </section>
      {message ? <p className="text-sm text-destructive">{message}</p> : null}
    </main>
  );
}
