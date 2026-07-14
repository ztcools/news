import Link from "next/link";

export function Header() {
  return (
    <header className="sticky top-0 z-20 border-b hairline bg-white/85 backdrop-blur">
      <div className="mx-auto flex max-w-content items-center gap-6 px-5 py-3.5">
        <Link href="/" className="flex items-center gap-2">
          <span className="flex h-6 w-6 items-center justify-center rounded-md bg-brand-600 text-xs font-bold text-white">
            AI
          </span>
          <span className="text-[15px] font-semibold tracking-tight">
            AI Intelligence
          </span>
        </Link>

        <nav className="hidden items-center gap-5 text-sm text-ink-muted sm:flex">
          <Link href="/#today" className="hover:text-ink">
            今日
          </Link>
          <Link href="/#trending" className="hover:text-ink">
            热门
          </Link>
          <Link href="/#latest" className="hover:text-ink">
            最新
          </Link>
          <Link href="/tags" className="hover:text-ink">
            分类
          </Link>
        </nav>

        <form action="/search" className="ml-auto w-full max-w-xs" role="search">
          <input
            type="search"
            name="q"
            placeholder="搜索事件、公司、技术…"
            className="w-full rounded-lg border hairline bg-neutral-50 px-3 py-1.5 text-sm outline-none transition focus:border-brand-400 focus:bg-white focus:ring-2 focus:ring-brand-100"
          />
        </form>
      </div>
    </header>
  );
}
