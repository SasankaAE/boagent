"use client";

import { FormEvent, useEffect, useState } from "react";
import { useRouter } from "next/navigation";

import { Button } from "@/components/ui/button";
import { apiUrl } from "@/lib/api";
import { createBrowserSupabase } from "@/lib/supabase";

export function FinishDeletion({ token }: { token: string }) {
  const router = useRouter();
  const [email, setEmail] = useState("");
  const [signedInAs, setSignedInAs] = useState("");
  const [message, setMessage] = useState("");

  useEffect(() => {
    void createBrowserSupabase().auth.getUser().then(({ data }) => {
      setSignedInAs(data.user?.email ?? "");
    });
  }, []);

  async function onSubmit(event: FormEvent) {
    event.preventDefault();
    setMessage("");
    const response = await fetch(apiUrl("/api/v1/me"), {
      method: "DELETE",
      headers: {
        Authorization: `Bearer ${token}`,
        "Content-Type": "application/json",
      },
      body: JSON.stringify({ email }),
    });
    if (response.status === 204) {
      await createBrowserSupabase().auth.signOut();
      router.push("/login");
      return;
    }
    const payload: unknown = await response.json().catch(() => null);
    const text =
      typeof payload === "object" && payload !== null && "message" in payload
        ? String(payload.message)
        : "Could not finish deletion.";
    setMessage(text);
  }

  return (
    <main className="mx-auto flex min-h-screen max-w-md flex-col justify-center gap-6 px-6">
      <h1 className="text-3xl font-semibold tracking-tight">Finish deletion</h1>
      <p className="text-sm leading-6">
        The ledger was removed, and the sign-in account is still active. Type the account email to finish deletion.
        Refreshing or logging in again returns to this screen.
      </p>
      {signedInAs ? <p className="text-sm">Signed in as {signedInAs}.</p> : null}
      <form className="flex flex-col gap-4" onSubmit={onSubmit}>
        <label className="flex flex-col gap-1 text-sm">
          Email confirmation
          <input className="h-9 rounded-lg border px-3" type="email" value={email} onChange={(event) => setEmail(event.target.value)} autoComplete="off" required />
        </label>
        {message ? <p className="text-sm">{message}</p> : null}
        <Button type="submit">Finish deletion</Button>
      </form>
    </main>
  );
}
