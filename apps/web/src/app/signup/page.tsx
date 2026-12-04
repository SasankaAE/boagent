"use client";

import Link from "next/link";
import { FormEvent, useState } from "react";

import { Button } from "@/components/ui/button";
import { createBrowserSupabase } from "@/lib/supabase";

export default function SignupPage() {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [message, setMessage] = useState("");

  async function onSubmit(event: FormEvent) {
    event.preventDefault();
    setMessage("");
    const { error } = await createBrowserSupabase().auth.signUp({
      email,
      password,
      options: { emailRedirectTo: `${window.location.origin}/login` },
    });
    setMessage(error ? error.message : "Check your email and confirm the address before logging in.");
  }

  return (
    <main className="mx-auto flex min-h-screen max-w-md flex-col justify-center gap-6 px-6">
      <h1 className="text-3xl font-semibold tracking-tight">Create an account</h1>
      <form className="flex flex-col gap-4" onSubmit={onSubmit}>
        <label className="flex flex-col gap-1 text-sm">
          Email
          <input className="h-9 rounded-lg border px-3" type="email" value={email} onChange={(event) => setEmail(event.target.value)} required />
        </label>
        <label className="flex flex-col gap-1 text-sm">
          Password
          <input className="h-9 rounded-lg border px-3" type="password" value={password} onChange={(event) => setPassword(event.target.value)} required minLength={8} />
        </label>
        {message ? <p className="text-sm">{message}</p> : null}
        <Button type="submit">Sign up</Button>
      </form>
      <p className="text-sm">
        <Link className="underline" href="/login">Log in</Link>
        {" · "}
        <Link className="underline" href="/privacy">Privacy policy</Link>
      </p>
    </main>
  );
}
