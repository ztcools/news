import Link from "next/link";
import { api } from "@/lib/api";
import { EventCard } from "@/components/EventCard";
import { EmptyState } from "@/components/EmptyState";

export const dynamic = "force-dynamic";

export default async function TagPage({
  params,
}: {
  params: Promise<{ slug: string }>;
}) {
  const { slug } = await params;
  const events = await api.byTag(slug);

  return (
    <div className="py-8">
      <Link href="/tags" className="text-sm text-ink-muted hover:text-brand-700">
        ← 全部分类
      </Link>
      <h1 className="mb-6 mt-3 text-xl font-semibold tracking-tight">
        标签：<span className="text-brand-700">{slug}</span>
      </h1>

      {events.length === 0 ? (
        <EmptyState message="该标签下暂无事件。" />
      ) : (
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {events.map((e) => (
            <EventCard key={e.slug} event={e} />
          ))}
        </div>
      )}
    </div>
  );
}
