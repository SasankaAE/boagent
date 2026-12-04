import Link from "next/link";

export default function PrivacyPage() {
  const contact = process.env.NEXT_PUBLIC_CONTACT_EMAIL?.trim() ?? "";

  return (
    <main className="mx-auto flex min-h-screen max-w-xl flex-col justify-center gap-4 px-6 py-16">
      <h1 className="text-3xl font-semibold tracking-tight">Privacy policy</h1>
      <p className="leading-7">
        This page describes how Boagent handles data. It is product information, not a legal review.
      </p>
      <h2 className="text-lg font-semibold">What is stored</h2>
      <p className="leading-7">
        Boagent stores the account email, the profile (display name, timezone, currency, savings target, and plan),
        the ledger (categories, transactions, and budgets), and savings goals.
      </p>
      <h2 className="text-lg font-semibold">Where it lives</h2>
      <p className="leading-7">
        Sign-in data lives in Supabase Auth. The profile, ledger, and goals live in Postgres hosted on Render.
        The browser keeps the session. The API secret used to delete a sign-in account is not sent to the browser.
      </p>
      <h2 className="text-lg font-semibold">Use and deletion</h2>
      <p className="leading-7">
        Financial rows are not sold. They remain until you delete the account from Settings. Deletion removes the
        profile, ledger, and goals from the live database, then asks Supabase to delete the Auth user.
      </p>
      <p className="leading-7">
        The live database then keeps one marker in <span className="font-mono">deleted_accounts</span>: the account id
        and nothing else. It does not store the email, name, or any financial row. Row security lets the app role read
        or insert only the marker for the signed-in account. The database owner can read the ids in order to find a
        deletion that stopped before sign-in was removed. The marker stops a later sign-in from recreating the profile
        and the starter categories.
      </p>
      <p className="leading-7">
        Render database backups and Supabase systems may still contain a copy of the deleted ledger and of this
        account id until those services expire it. This page does not state a retention period, because that period
        is not verified here.
      </p>
      <h2 className="text-lg font-semibold">Contact</h2>
      <p className="leading-7">
        {contact ? (
          <a className="underline" href={`mailto:${contact}`}>{contact}</a>
        ) : (
          "A contact address is not configured."
        )}
      </p>
      <Link href="/" className="text-sm underline underline-offset-4">
        Back to home
      </Link>
    </main>
  );
}
