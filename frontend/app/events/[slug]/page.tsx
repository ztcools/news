import { notFound } from "next/navigation";
import type { Metadata } from "next";
import { api } from "@/lib/api";
import type { EventDetail } from "@/lib/types";
import { EventDetailContent } from "@/components/EventDetailContent";

export const revalidate = 300;

async function load(slug: string): Promise<EventDetail | null> {
  try {
    return await api.detail(slug);
  } catch {
    return null;
  }
}

export async function generateMetadata({
  params,
}: {
  params: Promise<{ slug: string }>;
}): Promise<Metadata> {
  const { slug } = await params;
  const event = await load(slug);
  if (!event) return { title: "事件不存在 · AI Intelligence" };
  return {
    title: `${event.title} · AI Intelligence`,
    description: event.one_liner ?? undefined,
  };
}

export default async function EventDetailPage({
  params,
}: {
  params: Promise<{ slug: string }>;
}) {
  const { slug } = await params;
  const event = await load(slug);
  if (!event) notFound();

  return <EventDetailContent event={event} />;
}
