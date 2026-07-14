export function EmptyState({ message }: { message: string }) {
  return (
    <div className="rounded-xl border border-dashed hairline bg-neutral-50 px-6 py-10 text-center text-sm text-ink-faint">
      {message}
    </div>
  );
}
