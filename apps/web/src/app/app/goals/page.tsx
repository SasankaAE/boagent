"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { FormEvent, useEffect, useState } from "react";

import { Button } from "@/components/ui/button";
import { apiUrl, readProfile, type Profile } from "@/lib/api";
import { formatAmount, formatSavingsRate, parseMinorUnits } from "@/lib/money";
import { createBrowserSupabase } from "@/lib/supabase";

type Goal = {
  id: number;
  name: string;
  target_amount_minor: number;
  saved_amount_minor: number;
  target_date: string | null;
  archived: boolean;
  progress_bps: number;
  remaining_minor: number;
  above_target_minor: number;
};

function minorToInput(amountMinor: number): string {
  const absolute = Math.abs(amountMinor);
  const whole = Math.trunc(absolute / 100);
  const fraction = absolute % 100;
  return `${whole}.${fraction.toString().padStart(2, "0")}`;
}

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

export default function GoalsPage() {
  const router = useRouter();
  const [token, setToken] = useState("");
  const [profile, setProfile] = useState<Profile | null>(null);
  const [goals, setGoals] = useState<Goal[]>([]);
  const [name, setName] = useState("");
  const [target, setTarget] = useState("");
  const [saved, setSaved] = useState("");
  const [targetDate, setTargetDate] = useState("");
  const [drafts, setDrafts] = useState<Record<number, { name: string; target: string; saved: string; date: string }>>({});
  const [message, setMessage] = useState("");

  useEffect(() => {
    let cancelled = false;
    void createBrowserSupabase().auth.getSession().then(async ({ data }) => {
      const access = data.session?.access_token;
      if (!access) {
        router.replace("/login");
        return;
      }
      try {
        const next = await readProfile(access);
        if (!next.currency_code) {
          router.replace("/app/onboarding");
          return;
        }
        const response = await send(access, "/api/v1/goals?include_archived=true", "GET");
        if (!response.ok) {
          throw new Error("Could not load goals.");
        }
        const body = (await response.json()) as { goals: Goal[] };
        if (!cancelled) {
          setToken(access);
          setProfile(next);
          setGoals(body.goals);
          setDrafts(
            Object.fromEntries(
              body.goals.map((goal) => [
                goal.id,
                {
                  name: goal.name,
                  target: minorToInput(goal.target_amount_minor),
                  saved: minorToInput(goal.saved_amount_minor),
                  date: goal.target_date ?? "",
                },
              ]),
            ),
          );
        }
      } catch (error) {
        if (!cancelled) {
          setMessage(error instanceof Error ? error.message : "Could not load goals.");
        }
      }
    });
    return () => {
      cancelled = true;
    };
  }, [router]);

  const currency = profile?.currency_code ?? "";

  function draftAmount(value: string): number | null {
    return parseMinorUnits(value);
  }

  async function createGoal(event: FormEvent) {
    event.preventDefault();
    const targetMinor = draftAmount(target);
    const savedMinor = saved.trim() === "" ? 0 : draftAmount(saved);
    if (targetMinor === null || savedMinor === null || targetMinor <= 0) {
      setMessage("Enter amounts like 10.00.");
      return;
    }
    const response = await send(token, "/api/v1/goals", "POST", {
      name,
      target_amount_minor: targetMinor,
      saved_amount_minor: savedMinor,
      target_date: targetDate || null,
    });
    if (!response.ok) {
      setMessage("Could not save the goal.");
      return;
    }
    const goal = (await response.json()) as Goal;
    setGoals((current) => [...current, goal]);
    setDrafts((current) => ({
      ...current,
      [goal.id]: {
        name: goal.name,
        target: minorToInput(goal.target_amount_minor),
        saved: minorToInput(goal.saved_amount_minor),
        date: goal.target_date ?? "",
      },
    }));
    setName("");
    setTarget("");
    setSaved("");
    setTargetDate("");
    setMessage("");
  }

  async function saveGoal(goal: Goal) {
    const draft = drafts[goal.id];
    const targetMinor = draftAmount(draft.target);
    const savedMinor = draftAmount(draft.saved);
    if (targetMinor === null || savedMinor === null || targetMinor <= 0) {
      setMessage("Enter amounts like 10.00.");
      return;
    }
    const response = await send(token, `/api/v1/goals/${goal.id}`, "PATCH", {
      name: draft.name,
      target_amount_minor: targetMinor,
      saved_amount_minor: savedMinor,
      target_date: draft.date || null,
    });
    if (!response.ok) {
      setMessage("Could not update the goal.");
      return;
    }
    const next = (await response.json()) as Goal;
    setGoals((current) => current.map((item) => (item.id === goal.id ? next : item)));
    setMessage("");
  }

  async function unarchive(goal: Goal) {
    const response = await send(token, `/api/v1/goals/${goal.id}/unarchive`, "POST");
    if (!response.ok) {
      setMessage("Could not restore the goal. The current plan already has an active goal.");
      return;
    }
    const next = (await response.json()) as Goal;
    setGoals((current) => current.map((item) => (item.id === goal.id ? next : item)));
    setMessage("");
  }

  async function archive(goal: Goal) {
    const response = await send(token, `/api/v1/goals/${goal.id}/archive`, "POST");
    if (!response.ok) {
      setMessage("Could not archive the goal.");
      return;
    }
    const next = (await response.json()) as Goal;
    setGoals((current) => current.map((item) => (item.id === goal.id ? next : item)));
    setMessage("");
  }

  return (
    <main className="mx-auto flex min-h-screen max-w-3xl flex-col gap-8 px-6 py-10">
      <div className="flex items-center justify-between">
        <h1 className="text-3xl font-semibold tracking-tight">Savings goals</h1>
        <Link className="text-sm underline" href="/app">Back</Link>
      </div>
      {profile ? <p className="text-sm">Amounts are in {profile.currency_code}.</p> : <p>Loading…</p>}
      <form className="grid gap-3" onSubmit={(event) => void createGoal(event)}>
        <input className="h-9 rounded-lg border px-3" placeholder="Name" value={name} onChange={(event) => setName(event.target.value)} required />
        <input className="h-9 rounded-lg border px-3" inputMode="decimal" placeholder="Target 0.00" value={target} onChange={(event) => setTarget(event.target.value)} required />
        <input className="h-9 rounded-lg border px-3" inputMode="decimal" placeholder="Saved 0.00" value={saved} onChange={(event) => setSaved(event.target.value)} />
        <input className="h-9 rounded-lg border px-3" type="date" value={targetDate} onChange={(event) => setTargetDate(event.target.value)} />
        <Button type="submit">Add goal</Button>
      </form>
      {goals.length === 0 ? <p className="text-sm">No savings goals yet.</p> : null}
      <ul className="flex flex-col gap-4">
        {goals.map((goal) => {
          const draft = drafts[goal.id];
          return (
            <li key={goal.id} className="grid gap-2 border-b pb-4">
              <p className="text-sm">
                {currency ? formatAmount(goal.saved_amount_minor, currency) : goal.saved_amount_minor} saved of{" "}
                {currency ? formatAmount(goal.target_amount_minor, currency) : goal.target_amount_minor}
                {" · "}
                {formatSavingsRate(goal.progress_bps)}
                {goal.archived ? " · Archived" : ""}
              </p>
              {goal.above_target_minor > 0 && currency ? (
                <p className="text-sm">{formatAmount(goal.above_target_minor, currency)} above the target.</p>
              ) : null}
              {draft ? (
                <form className="grid gap-2" onSubmit={(event) => { event.preventDefault(); void saveGoal(goal); }}>
                  <input className="h-9 rounded-lg border px-3" value={draft.name} onChange={(event) => setDrafts((current) => ({ ...current, [goal.id]: { ...draft, name: event.target.value } }))} required />
                  <input className="h-9 rounded-lg border px-3" inputMode="decimal" value={draft.target} onChange={(event) => setDrafts((current) => ({ ...current, [goal.id]: { ...draft, target: event.target.value } }))} required />
                  <input className="h-9 rounded-lg border px-3" inputMode="decimal" value={draft.saved} onChange={(event) => setDrafts((current) => ({ ...current, [goal.id]: { ...draft, saved: event.target.value } }))} required />
                  <input className="h-9 rounded-lg border px-3" type="date" value={draft.date} onChange={(event) => setDrafts((current) => ({ ...current, [goal.id]: { ...draft, date: event.target.value } }))} />
                  <div className="flex gap-3">
                    <Button type="submit">Save</Button>
                    {goal.archived ? (
                      <Button type="button" variant="outline" onClick={() => void unarchive(goal)}>Restore</Button>
                    ) : (
                      <Button type="button" variant="outline" onClick={() => void archive(goal)}>Archive</Button>
                    )}
                  </div>
                </form>
              ) : null}
            </li>
          );
        })}
      </ul>
      {message ? <p className="text-sm text-destructive">{message}</p> : null}
    </main>
  );
}
