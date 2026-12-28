"use client";
import Link from "next/link";
import { FormEvent, useState } from "react";
import { IconSearch } from "@/components/Icons";
import { SkeletonRows, Status } from "@/components/ui";
import { api, money, SearchHit } from "@/lib/api";

const EXAMPLES = ["medical supplies", "cloud hosting", "laptop stand", "office furniture"];
const MODES = [["hybrid", "Hybrid"], ["keyword", "Keyword"], ["semantic", "Semantic"]] as const;
const SCOPES = [["all", "Invoices and pages"], ["invoices", "Invoices"], ["pages", "Page text"]] as const;
const MODE_HELP: Record<string, string> = {
  hybrid: "Combines keyword and meaning rankings.",
  keyword: "Exact words, invoice numbers and near-miss supplier names.",
  semantic: "Matches meaning: “medical supplies” also finds gloves and wound dressings.",
};

export default function Search() {
  const [f, setF] = useState({ q: "", mode: "hybrid", scope: "all", supplier: "", currency: "", status: "", date_from: "", date_to: "", min_total: "", max_total: "" });
  const [hits, setHits] = useState<SearchHit[] | null>(null);
  const [ranked, setRanked] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [showFilters, setShowFilters] = useState(false);

  async function run(e?: FormEvent, over?: Partial<typeof f>) {
    e?.preventDefault();
    const p = { ...f, ...over };
    if (over) setF(p);
    setBusy(true); setErr(null);
    try { const r = await api.search(Object.fromEntries(Object.entries(p).filter(([, v]) => v !== ""))); setHits(r.hits); setRanked(r.mode); }
    catch (x) { setErr((x as Error).message); }
    setBusy(false);
  }
  const set = (k: keyof typeof f) => (e: { target: { value: string } }) => setF({ ...f, [k]: e.target.value });
  const activeFilters = ["supplier", "currency", "status", "date_from", "date_to", "min_total", "max_total"].filter((k) => f[k as keyof typeof f]).length;

  return (
    <>
      <header className="head">
        <div className="grow">
          <h1>Search</h1>
          <p>Find invoices and page text across every processed document. {MODE_HELP[f.mode]}</p>
        </div>
      </header>

      <form onSubmit={run} role="search">
        <div className="searchbar">
          <div className="q">
            <IconSearch size={17} />
            <label htmlFor="q" className="sr-only">Search query</label>
            <input id="q" placeholder="Invoice number, supplier, product or phrase" value={f.q} onChange={set("q")} autoFocus />
          </div>
          <div className="radio" role="radiogroup" aria-label="Search mode">
            {MODES.map(([v, l]) => <button type="button" role="radio" key={v} aria-checked={f.mode === v} onClick={() => setF({ ...f, mode: v })}>{l}</button>)}
          </div>
          <button className="btn primary" disabled={busy}>{busy ? "Searching…" : "Search"}</button>
        </div>
        <div className="examples">
          <span>Examples:</span>
          {EXAMPLES.map((x) => <button type="button" key={x} onClick={() => run(undefined, { q: x })}>{x}</button>)}
          <div className="spacer" />
          <label className="row small" style={{ gap: "var(--s1)" }}>Look in
            <select value={f.scope} onChange={set("scope")} style={{ height: 30 }}>{SCOPES.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select>
          </label>
          <button type="button" className="btn sm" aria-expanded={showFilters} onClick={() => setShowFilters(!showFilters)}>
            {showFilters ? "Hide filters" : activeFilters ? `Filters (${activeFilters})` : "Filters"}
          </button>
        </div>
        {showFilters && <div className="filters">
          <label className="field">Supplier<input value={f.supplier} onChange={set("supplier")} /></label>
          <label className="field">Currency<input value={f.currency} onChange={set("currency")} placeholder="USD, EUR, BDT" /></label>
          <label className="field">Review status<select value={f.status} onChange={set("status")}><option value="">Any</option>{["auto_approved", "needs_review", "corrected", "approved"].map((s) => <option key={s} value={s}>{s.replace("_", " ")}</option>)}</select></label>
          <label className="field">Dated from<input type="date" value={f.date_from} onChange={set("date_from")} /></label>
          <label className="field">Dated to<input type="date" value={f.date_to} onChange={set("date_to")} /></label>
          <label className="field">Minimum total<input type="number" value={f.min_total} onChange={set("min_total")} /></label>
          <label className="field">Maximum total<input type="number" value={f.max_total} onChange={set("max_total")} /></label>
          <p className="xs muted" style={{ gridColumn: "1 / -1" }}>Leave the search box empty to list invoices by filters alone.</p>
        </div>}
      </form>

      {err && <div className="notice err" role="alert" style={{ marginTop: "var(--s4)" }}><div className="grow">Search failed ({err}). Check the API, then search again.</div></div>}

      {(hits || busy) && <div style={{ marginTop: "var(--s5)" }}>
        <div className="section"><h2>{busy ? "Searching" : `${hits!.length} ${hits!.length === 1 ? "result" : "results"}`}</h2>{!busy && <span className="tag">{ranked === "demo-word-match" ? "word match in the browser (read-only demo: the example queries show the real search)" : `${ranked || f.mode} ranking`}</span>}</div>
        <div className="table-wrap">
          <table>
            <thead><tr><th style={{ width: 80 }}>Type</th><th>Match</th><th>Document</th><th className="num">Score</th></tr></thead>
            <tbody>
              {busy && <SkeletonRows cols={4} rows={4} />}
              {!busy && hits!.map((h, n) => (
                <tr key={n}>
                  <td className="small muted">{h.kind === "invoice" ? "Invoice" : "Page"}</td>
                  <td>{h.invoice ? <>
                    <div><span className="name mono">{h.invoice.invoice_number ?? "no number"}</span> <span className="muted">{h.invoice.supplier_name ?? "unknown supplier"} to {h.invoice.customer_name ?? "unknown customer"}</span></div>
                    <div className="row small" style={{ marginTop: "var(--s0)", gap: "var(--s2)" }}>
                      <span className="mono ink">{money(h.invoice.total, h.invoice.currency)}</span>
                      <span className="muted">{h.invoice.invoice_date ?? "no date"}</span>
                      <Status s={h.invoice.review_status} />
                      {h.invoice.source_kind === "register" && <span className="muted">from the spreadsheet register</span>}
                    </div>
                  </> : <><div className="xs muted">Page {h.page_no}</div><div className="small" dangerouslySetInnerHTML={{ __html: escapeAndMark(h.snippet || "") }} /></>}</td>
                  <td><Link href={`/documents/${h.document_id}`} className="small" style={{ overflowWrap: "anywhere" }}>{h.document_name}</Link></td>
                  <td className="num muted small">{h.score.toFixed(3)}</td>
                </tr>))}
              {!busy && !hits!.length && <tr><td colSpan={4}><div className="empty"><h3>No matches</h3>Try Semantic mode, a shorter phrase, or fewer filters.</div></td></tr>}
            </tbody>
          </table>
        </div>
      </div>}
    </>
  );
}

// snippets come from document text: escape everything, then turn the «…» highlight markers into <mark>
function escapeAndMark(s: string) {
  const esc = s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
  return esc.replace(/«/g, "<mark>").replace(/»/g, "</mark>");
}
