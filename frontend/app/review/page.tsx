"use client";
import Link from "next/link";
import { useEffect, useMemo, useState } from "react";
import { humanCode, SkeletonRows, Sort, SortTh, Status } from "@/components/ui";
import { api, Invoice, money } from "@/lib/api";

type Key = "number" | "supplier" | "total" | "confidence";

export default function Review() {
  const [rows, setRows] = useState<Invoice[] | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [code, setCode] = useState("");
  const [sort, setSort] = useState<Sort<Key>>({ key: "confidence", dir: "ascending" });
  const load = () => api.reviewQueue().then((r) => { setRows(r); setErr(null); }).catch((e) => setErr((e as Error).message));
  useEffect(() => { load(); }, []);

  const open = (r: Invoice) => r.issues.filter((i) => !i.resolved && i.severity !== "info");
  const counts = useMemo(() => {
    const c: Record<string, number> = {};
    rows?.forEach((r) => new Set(open(r).map((i) => i.code)).forEach((k) => { c[k] = (c[k] || 0) + 1; }));
    return Object.entries(c).sort((a, b) => b[1] - a[1]);
  }, [rows]);
  const shown = useMemo(() => {
    const v = (r: Invoice): string | number => ({ number: r.invoice_number ?? "", supplier: (r.supplier_name ?? "").toLowerCase(), total: r.total ?? -1, confidence: r.overall_confidence ?? -1 })[sort.key];
    return (rows ?? []).filter((r) => !code || open(r).some((i) => i.code === code))
      .sort((a, b) => { const x = v(a), y = v(b); const o = x < y ? -1 : x > y ? 1 : 0; return sort.dir === "ascending" ? o : -o; });
  }, [rows, code, sort]);

  return (
    <>
      <header className="head">
        <div className="grow">
          <h1>Review queue</h1>
          <p>{rows ? `${rows.length} ${rows.length === 1 ? "record needs" : "records need"} a decision.` : "Loading records."} Open one to compare it with the original, correct it and approve it. Lowest confidence first.</p>
        </div>
      </header>

      {err && <div className="notice err" role="alert"><div className="grow">The review queue could not be loaded ({err}).</div><button className="btn sm" onClick={load}>Try again</button></div>}

      {counts.length > 0 && <div className="section">
        <div className="tabs" role="tablist" aria-label="Filter by reason">
          <button role="tab" aria-selected={!code} onClick={() => setCode("")}>All<span className="n">{rows?.length ?? 0}</span></button>
          {counts.map(([c, n]) => <button key={c} role="tab" aria-selected={code === c} onClick={() => setCode(c)}>{humanCode(c)}<span className="n">{n}</span></button>)}
        </div>
      </div>}

      <div className="table-wrap">
        <table>
          <thead><tr>
            <SortTh k="number" label="Invoice" sort={sort} onSort={setSort} />
            <SortTh k="supplier" label="Supplier" sort={sort} onSort={setSort} />
            <SortTh k="total" label="Total" sort={sort} onSort={setSort} num />
            <SortTh k="confidence" label="Confidence" sort={sort} onSort={setSort} num />
            <th>Why it needs review</th>
            <th><span className="sr-only">Open</span></th>
          </tr></thead>
          <tbody>
            {!rows && !err && <SkeletonRows cols={6} />}
            {shown.map((r) => {
              const pct = r.overall_confidence !== null ? Math.round(r.overall_confidence * 100) : null;
              const iss = open(r).sort((a, b) => (a.severity === "error" ? 0 : 1) - (b.severity === "error" ? 0 : 1));
              return (
                <tr key={r.id}>
                  <td><Link href={`/documents/${r.document_id}?invoice=${r.id}`} className="name mono">{r.invoice_number ?? "no number"}</Link>
                    <div className="sub-line">{r.source_kind === "register" ? `Register row ${r.row_ref}` : r.page_start ? `Page ${r.page_start}` : ""}</div></td>
                  <td>{r.supplier_name ?? <span className="muted">not found</span>}</td>
                  <td className="num ink">{money(r.total, r.currency)}</td>
                  <td className="num" style={{ color: pct === null ? "var(--muted)" : pct < 60 ? "var(--err)" : pct < 85 ? "var(--warn)" : "var(--ink)" }}>{pct ?? "—"}</td>
                  <td style={{ maxWidth: 480 }}>{iss.slice(0, 3).map((i) => <div key={i.id} className="small" style={{ marginBottom: "var(--s0)" }}><Status s={i.severity} /> <span className="ink">{humanCode(i.code)}.</span> <span className="muted">{i.message}</span></div>)}
                    {iss.length > 3 && <div className="xs muted">and {iss.length - 3} more</div>}</td>
                  <td className="actions"><Link className="btn sm" href={`/documents/${r.document_id}?invoice=${r.id}`}>Open</Link></td>
                </tr>
              );
            })}
            {rows && !shown.length && <tr><td colSpan={6}><div className="empty"><h3>{code ? "Nothing left for this reason" : "The queue is empty"}</h3>{code ? "Pick another reason above." : "Every extracted record passed validation or has been reviewed."}</div></td></tr>}
          </tbody>
        </table>
      </div>
    </>
  );
}
