"use client";

import { useEffect, useState, type ReactNode } from "react";

import { FinishDeletion } from "@/components/finish-deletion";
import { isAccountDeleted, readProfile } from "@/lib/api";
import { createBrowserSupabase } from "@/lib/supabase";

type Gate = "loading" | "anonymous" | "ready" | "deleted";

export default function AppLayout({ children }: { children: ReactNode }) {
  const [gate, setGate] = useState<Gate>("loading");
  const [token, setToken] = useState("");

  useEffect(() => {
    let cancelled = false;
    void createBrowserSupabase().auth.getSession().then(async ({ data }) => {
      const access = data.session?.access_token;
      if (!access) {
        if (!cancelled) {
          setGate("anonymous");
        }
        return;
      }
      try {
        await readProfile(access);
        if (!cancelled) {
          setGate("ready");
        }
      } catch (error) {
        if (cancelled) {
          return;
        }
        if (isAccountDeleted(error)) {
          setToken(access);
          setGate("deleted");
          return;
        }
        setGate("ready");
      }
    });
    return () => {
      cancelled = true;
    };
  }, []);

  if (gate === "loading") {
    return <p className="px-6 py-16 text-sm">Loading…</p>;
  }
  if (gate === "deleted") {
    return <FinishDeletion token={token} />;
  }
  return children;
}
