import Link from "next/link";
import { api } from "@/lib/api";
import type { TagWithCount } from "@/lib/types";
import { SectionHeading } from "@/components/ui";
import { EmptyState } from "@/components/EmptyState";

export const dynamic = "force-dynamic";

const KIND_META: { kind: string; title: string; subtitle: string }[] = [
  { kind: "company", title: "公司", subtitle: "按厂商与团队浏览" },
  { kind: "technology", title: "技术", subtitle: "LLM / Agent / MCP 等方向" },
  { kind: "topic", title: "主题", subtitle: "开源 / Infra / 工具等主题" },
];

function TagGroup({ tags }: { tags: TagWithCount[] }) {
  return (
    <div className="flex flex-wrap gap-2">
      {tags.map((t) => (
        <Link
          key={t.slug}
          href={`/tags/${t.slug}`}
          className="inline-flex items-center gap-1.5 rounded-lg border hairline bg-white px-3 py-1.5 text-sm transition hover:border-brand-300 hover:text-brand-700"
        >
          {t.name}
          <span className="text-xs tabular-nums text-ink-faint">
            {t.event_count}
          </span>
        </Link>
      ))}
    </div>
  );
}

export default async function TagsPage() {
  const tags = await api.tags();

  return (
    <div className="py-8">
      <SectionHeading title="分类浏览" subtitle="按公司、技术与主题探索事件" />
      {tags.length === 0 ? (
        <EmptyState message="暂无标签。" />
      ) : (
        <div className="space-y-10">
          {KIND_META.map(({ kind, title, subtitle }) => {
            const group = tags.filter((t) => t.kind === kind);
            if (group.length === 0) return null;
            return (
              <section key={kind}>
                <h2 className="mb-1 text-base font-semibold">{title}</h2>
                <p className="mb-3 text-sm text-ink-faint">{subtitle}</p>
                <TagGroup tags={group} />
              </section>
            );
          })}
        </div>
      )}
    </div>
  );
}
