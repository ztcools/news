import { cookies } from "next/headers";
import { api } from "@/lib/api";
import { EventCard } from "@/components/EventCard";
import { SectionHeading } from "@/components/ui";
import { EmptyState } from "@/components/EmptyState";
import { t } from "@/lib/i18n";

export const dynamic = "force-dynamic";

interface GroupedEvents {
  entity: string;
  events: Awaited<ReturnType<typeof api.latest>>;
}

export default async function HomePage() {
  const cookieStore = await cookies();
  const locale = (cookieStore.get("lang")?.value === "en" ? "en" : "zh") as "en" | "zh";

  const allEvents = await api.latest(100);

  // 按公司分组
  const groups: Record<string, typeof allEvents> = {};
  for (const e of allEvents) {
    const entity = e.entities[0] || "Other";
    if (!groups[entity]) groups[entity] = [];
    groups[entity].push(e);
  }

  const groupList: GroupedEvents[] = Object.entries(groups).map(
    ([entity, events]) => ({ entity, events })
  );

  // 排序：OpenAI 排第一，Anthropic 第二，Google 第三
  const order: Record<string, number> = { OpenAI: 0, Anthropic: 1, Google: 2 };
  groupList.sort(
    (a, b) => (order[a.entity] ?? 99) - (order[b.entity] ?? 99)
  );

  const empty = allEvents.length === 0;

  return (
    <div className="py-8">
      {/* Hero */}
      <section className="mb-10 max-w-2xl">
        <h1 className="text-2xl font-semibold tracking-tight sm:text-3xl">
          {t("hero.title", locale)}
        </h1>
        <p className="mt-3 text-[15px] leading-relaxed text-ink-muted">
          {t("hero.subtitle", locale)}
        </p>
        <p className="mt-2 text-sm text-ink-faint">
          {locale === "zh"
            ? "聚焦 OpenAI / Anthropic / Google 三家公司的 AI 官方一手动态。"
            : "Focusing on official AI updates from OpenAI, Anthropic, and Google."}
        </p>
      </section>

      {empty && (
        <EmptyState message={t("empty.default", locale)} />
      )}

      {groupList.map((group) => (
        <section key={group.entity} className="mb-12">
          <SectionHeading
            title={group.entity}
            subtitle={
              locale === "zh"
                ? `${group.events.length} 篇官方动态`
                : `${group.events.length} official updates`
            }
          />
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
            {group.events.map((e) => (
              <EventCard key={e.slug} event={e} />
            ))}
          </div>
        </section>
      ))}
    </div>
  );
}
