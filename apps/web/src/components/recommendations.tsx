import { formatAmount } from "@/lib/money";

export type Recommendation = {
  rule_id: string;
  severity: string;
  title: string;
  explanation: string;
  amount_minor: number;
};

export function RecommendationList({
  items,
  omitted,
  currency,
}: {
  items: Recommendation[];
  omitted: number;
  currency: string;
}) {
  if (items.length === 0) {
    return <p className="text-sm">No recommendations for this month.</p>;
  }
  return (
    <div className="flex flex-col gap-3">
      {items.map((item) => (
        <article key={`${item.rule_id}-${item.title}`} className="rounded-lg border p-3 text-sm">
          <h2 className="font-medium">{item.title}</h2>
          <p className="mt-1">{item.explanation}</p>
          <p className="mt-1 text-muted-foreground">{formatAmount(item.amount_minor, currency)}</p>
        </article>
      ))}
      {omitted > 0 ? (
        <p className="text-sm">{omitted} more recommendations are not included on the Free plan.</p>
      ) : null}
    </div>
  );
}
