export type KeyValueItem = {
  label: string;
  value: React.ReactNode;
};

export function KeyValueList({ items }: { items: KeyValueItem[] }) {
  return (
    <dl className="divide-y divide-border rounded-lg border border-border bg-surface">
      {items.map((item) => (
        <div key={item.label} className="flex items-center justify-between gap-4 px-4 py-2.5 text-sm">
          <dt className="text-muted">{item.label}</dt>
          <dd className="font-medium text-text">{item.value}</dd>
        </div>
      ))}
    </dl>
  );
}
