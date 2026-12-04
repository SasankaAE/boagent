"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { FormEvent, useState } from "react";

import { Button } from "@/components/ui/button";
import { createBrowserSupabase } from "@/lib/supabase";

export default function LoginPage() {
  const router = useRouter();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [message, setMessage] = useState("");

  async function onSubmit(event: FormEvent) {
    event.preventDefault();
    setMessage("");
    const { error } = await createBrowserSupabase().auth.signInWithPassword({ email, password });
    if (error) {
      setMessage(error.message);
      return;
    }
    router.push("/app");
  }

  return (
    <main className="mx-auto flex min-h-screen max-w-md flex-col justify-center gap-6 px-6">
      <h1 className="text-3xl font-semibold tracking-tight">Log in</h1>
      <form className="flex flex-col gap-4" onSubmit={onSubmit}>
        <label className="flex flex-col gap-1 text-sm">
          Email
          <input className="h-9 rounded-lg border px-3" type="email" value={email} onChange={(event) => setEmail(event.target.value)} required />
        </label>
        <label className="flex flex-col gap-1 text-sm">
          Password
          <input className="h-9 rounded-lg border px-3" type="password" value={password} onChange={(event) => setPassword(event.target.value)} required />
        </label>
        {message ? <p className="text-sm text-destructive">{message}</p> : null}
        <Button type="submit">Log in</Button>
      </form>
      <p className="text-sm">
        <Link className="underline" href="/signup">Create an account</Link>
        {" · "}
        <Link className="underline" href="/forgot-password">Forgot password</Link>
        {" · "}
        <Link className="underline" href="/privacy">Privacy policy</Link>
      </p>
    </main>
  );
}
