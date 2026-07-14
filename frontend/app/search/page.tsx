import { api } from "@/lib/api";
import { EventCard } from "@/components/EventCard";
import { EmptyState } from "@/components/EmptyState";

export const dynamic = "force-dynamic";

export default async function SearchPage({
  searchParams,
}: {
  searchParams: Promise<{ q?: string }>;
}) {
  const { q } = await searchParams;
  const query = (q ?? "").trim();
  const events = query ? await api.search(query) : [];

  return (
    <div className="py-8">
      <form action="/search" role="search" className="mb-8">
        <input
          type="search"
          name="q"
          defaultValue={query}
          autoFocus
          placeholder="搜索事件、公司、技术…"
          className="w-full rounded-xl border hairline bg-white px-4 py-3 text-[15px] outline-none transition focus:border-brand-400 focus:ring-2 focus:ring-brand-100"
        />
      </form>

      {!query ? (
        <EmptyState message="输入关键词开始搜索。" />
      ) : events.length === 0 ? (
        <EmptyState message={`没有找到与「${query}」相关的事件。`} />
      ) : (
        <>
          <p className="mb-5 text-sm text-ink-faint">
            找到 {events.length} 个与「{query}」相关的事件
          </p>
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3">
            {events.map((e) => (
              <EventCard key={e.slug} event={e} />
            ))}
          </div>
        </>
      )}
    </div>
  );
}
