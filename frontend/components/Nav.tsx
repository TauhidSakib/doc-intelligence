"use client";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { IconCompare, IconDocs, IconMark, IconReview, IconSearch } from "./Icons";

type Health = { llm?: string; embeddings?: string } | null;

export default function Nav() {
  const p = usePathname();
  const [review, setReview] = useState<number | null>(null);
  const [health, setHealth] = useState<Health | "down">(null);
  useEffect(() => {
    const load = () => {
      api.stats().then((s) => setReview(s.needs_review)).catch(() => {});
      fetch("/health", { cache: "no-store" }).then((r) => (r.ok ? r.json() : Promise.reject())).then(setHealth).catch(() => setHealth("down"));
    };
    load();
    const t = setInterval(load, 10000);
    return () => clearInterval(t);
  }, []);
  const links: [string, string, React.ReactNode, number | null][] = [
    ["/", "Documents", <IconDocs key="d" size={17} />, null],
    ["/review", "Review queue", <IconReview key="r" size={17} />, review],
    ["/search", "Search", <IconSearch key="s" size={17} />, null],
    ["/cross-check", "Cross-check", <IconCompare key="c" size={17} />, null],
  ];
  const active = (href: string) => (href === "/" ? p === "/" || p.startsWith("/documents") : p.startsWith(href));
  return (
    <aside className="side">
      <Link href="/" className="brand"><IconMark size={20} />DocIntel</Link>
      <nav aria-label="Main">
        {links.map(([href, label, icon, count]) => (
          <Link key={href} href={href} aria-current={active(href) ? "page" : undefined}>
            {icon}<span className="lbl">{label}</span>
            {count ? <span className="count" aria-label={`${count} records need review`}>{count}</span> : null}
          </Link>
        ))}
      </nav>
      <div className="side-foot">
        {health === "down" ? <span className="down" role="status">API not reachable</span>
          : <dl>
              <div><dt>Extraction model</dt><dd>{health?.llm ?? "…"}</dd></div>
              <div><dt>Embeddings</dt><dd>{health?.embeddings ?? "…"}</dd></div>
            </dl>}
        <p className="credit">Built by Tauhidur Rahman Sakib · <a href="https://agentsplayground.me" target="_blank" rel="noopener noreferrer">portfolio</a><span className="trust"><svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden><path d="M12 3l8 3v6c0 4.5-3.4 8.3-8 9-4.6-.7-8-4.5-8-9V6l8-3z"/><path d="M9 12l2 2 4-4"/></svg>Security-hardened, tested against hostile files and injection. Your documents stay on your own server.</span></p>
      </div>
    </aside>
  );
}
