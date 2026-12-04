import Link from "next/link";

import { Button } from "@/components/ui/button";

export default function Home() {
  return (
    <main className="mx-auto flex min-h-screen max-w-xl flex-col justify-center gap-6 px-6">
      <p className="text-sm text-muted-foreground">Personal budget</p>
      <h1 className="text-3xl font-semibold tracking-tight">Boagent</h1>
      <p className="text-base leading-7">
        Track income and expenses in LKR or USD. English only for now. One
        currency per person, with no conversion.
      </p>
      <div className="flex gap-3">
        <Button nativeButton={false} render={<Link href="/signup" />}>Create an account</Button>
        <Button nativeButton={false} variant="outline" render={<Link href="/login" />}>Log in</Button>
        <Button nativeButton={false} variant="ghost" render={<Link href="/privacy" />}>Privacy policy</Button>
      </div>
    </main>
  );
}
