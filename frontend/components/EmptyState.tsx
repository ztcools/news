export function EmptyState({ message }: { message: string }) {
  return (
    <div className="rounded-2xl border-2 border-dashed border-hairline bg-white/60 px-6 py-12 text-center">
      <p className="text-[14px] text-ink-faint">{message}</p>
    </div>
  );
}
