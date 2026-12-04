"use client";

import Link from "next/link";
import { FormEvent, useState } from "react";

import { Button } from "@/components/ui/button";
import { createBrowserSupabase } from "@/lib/supabase";

export default function ResetPasswordPage() {
  const [password, setPassword] = useState("");
  const [message, setMessage] = useState("");

  async function onSubmit(event: FormEvent) {
    event.preventDefault();
    const { error } = await createBrowserSupabase().auth.updateUser({ password });
    setMessage(error ? error.message : "Password updated. You can log in.");
  }

  return (
    <main className="mx-auto flex min-h-screen max-w-md flex-col justify-center gap-6 px-6">
      <h1 className="text-3xl font-semibold tracking-tight">Choose a new password</h1>
      <form className="flex flex-col gap-4" onSubmit={onSubmit}>
        <label className="flex flex-col gap-1 text-sm">
          New password
          <input className="h-9 rounded-lg border px-3" type="password" value={password} onChange={(event) => setPassword(event.target.value)} required minLength={8} />
        </label>
        {message ? <p className="text-sm">{message}</p> : null}
        <Button type="submit">Update password</Button>
      </form>
      <p className="text-sm">
        <Link className="underline" href="/login">Log in</Link>
      </p>
    </main>
  );
}
