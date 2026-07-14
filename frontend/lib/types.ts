export interface Tag {
  slug: string;
  name: string;
  kind: "company" | "technology" | "topic";
}

export interface TagWithCount extends Tag {
  event_count: number;
}

export interface SourceRef {
  name: string;
  tier: number;
  url: string;
  published_at: string | null;
}

export interface EventSummary {
  slug: string;
  title: string;
  one_liner: string | null;
  entities: string[];
  recommendation_score: number;
  importance: number;
  heat_score: number;
  published_at: string | null;
  last_activity_at: string;
  tags: Tag[];
}

export interface EventDetail extends EventSummary {
  summary: string | null;
  why_matters: string | null;
  impact: string | null;
  audience: string | null;
  future_trend: string | null;
  primary_url: string;
  analyzed_at: string | null;
  sources: SourceRef[];
  related: EventSummary[];
}
