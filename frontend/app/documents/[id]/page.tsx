"use client";
import Link from "next/link";
import { use, useCallback, useEffect, useRef, useState } from "react";
import { IconRefresh } from "@/components/Icons";
import InvoiceEditor from "@/components/InvoiceEditor";
import { PipelineSteps } from "@/components/Motion";
import { fmtDuration, Status } from "@/components/ui";
import { api, bytes, DocDetail, Invoice, money, Page } from "@/lib/api";

const TABS = { file: "Original", text: "Extracted text", json: "JSON", history: "Processing log" } as const;
const METHOD: Record<string, string> = { text_layer: "Text layer", tesseract: "OCR (Tesseract)", rapidocr: "OCR (RapidOCR)", spreadsheet: "Spreadsheet", failed: "Unreadable" };

export default function DocumentPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  const [doc, setDoc] = useState<DocDetail | null>(null);
  const [pages, setPages] = useState<Page[]>([]);
  const [tab, setTab] = useState<keyof typeof TABS>("file");
  const [sel, setSel] = useState(0);
  const viewerRef = useRef<HTMLDivElement>(null);
  const [err, setErr] = useState<string | null>(null);      // first load failed: nothing to show
  const [warn, setWarn] = useState<string | null>(null);    // a refresh or an action failed: keep showing the data
  const loaded = useRef(false);
  const picked = useRef(false);

  const load = useCallback(async () => {
    try { setDoc(await api.document(id)); setErr(null); setWarn(null); loaded.current = true; }
    catch (e) {
      const m = (e as Error).message;
      if (!loaded.current) setErr(m);
      else { setWarn(`Could not refresh (${m}). Retrying…`); setTimeout(load, 4000); }
    }
  }, [id]);
  useEffect(() => { load(); }, [load]);
  useEffect(() => {  // deep link from the review queue: /documents/<id>?invoice=<invoice id>
    if (!doc || picked.current) return;
    picked.current = true;
    const want = new URLSearchParams(window.location.search).get("invoice");
    const n = want ? doc.invoices.findIndex((x) => x.id === want) : -1;
    if (n > 0) setSel(n);
  }, [doc]);
  useEffect(() => {
    if (!doc) return;
    if (doc.status === "queued" || doc.status === "processing") { const t = setTimeout(load, 1500); return () => clearTimeout(t); }
    api.pages(id).then(setPages).catch(() => {});
  }, [doc, id, load]);
  const selStart = doc?.invoices[sel]?.page_start;
  useEffect(() => {  // keep the page viewer on the selected record's first page
    const el = viewerRef.current?.querySelector<HTMLElement>(`[data-page="${selStart ?? 1}"]`);
    if (el && viewerRef.current) viewerRef.current.scrollTo({ top: el.offsetTop - 16 });
  }, [selStart, tab]);

  if (err) return <div className="notice err" role="alert"><div className="grow">This document could not be loaded ({err}). <Link href="/">Back to documents</Link></div></div>;
  if (!doc) return <div aria-busy="true"><span className="sk" style={{ width: 260, height: 22, marginBottom: 16 }} /><span className="sk" style={{ width: "60%" }} /></div>;

  const inv = doc.invoices[sel];
  const replace = (n: Invoice) => { setDoc({ ...doc, invoices: doc.invoices.map((x) => (x.id === n.id ? n : x)) }); load(); };
  const live = doc.status === "queued" || doc.status === "processing";
  const renderable = ["pdf", "image"].includes(doc.file_type) && !!doc.page_count && !live;
  const sheet = /xls|csv/.test(doc.file_type);
  const multi = doc.invoices.length > 1;

  return (
    <>
      <header className="head">
        <div className="grow">
          <nav className="crumbs" aria-label="Breadcrumb"><Link href="/">Documents</Link><span aria-hidden>/</span><span>{doc.original_name}</span></nav>
          <div className="row" style={{ gap: "var(--s2)" }}><h1 style={{ overflowWrap: "anywhere" }}>{doc.original_name}</h1><Status key={doc.status} s={doc.status} /></div>
          <dl className="meta">
            <div><dt>Type</dt><dd>{doc.file_type}</dd></div>
            <div><dt>Size</dt><dd>{bytes(doc.size_bytes)}</dd></div>
            <div><dt>{sheet ? "Sheets" : "Pages"}</dt><dd>{doc.page_count ?? "—"}</dd></div>
            <div><dt>Records</dt><dd>{doc.invoices.length}</dd></div>
            <div><dt>Processed in</dt><dd>{fmtDuration(doc.processing_ms)}</dd></div>
            <div><dt>Attempt</dt><dd>{doc.attempts}</dd></div>
          </dl>
        </div>
        {!live && doc.file_type !== "unknown" && <button className="btn" onClick={async () => { try { await api.reprocess(id); } catch (e) { setWarn(`Reprocess failed: ${(e as Error).message}.`); } load(); }}><IconRefresh size={15} />Reprocess</button>}
      </header>

      {warn && <div className="notice err" role="alert"><div className="grow">{warn}</div></div>}
      {live && <div className="notice" role="status"><div className="grow">
        <PipelineSteps stage={doc.stage} label={doc.original_name} />
        <div className="row"><Status s="processing" /><span>{doc.stage}</span><div className="spacer" /><span className="mono">{Math.round(doc.progress * 100)}%</span></div>
        <div className="bar live" style={{ width: "100%" }}><div style={{ transform: `scaleX(${Math.max(0.04, doc.progress)})` }} /></div>
      </div></div>}
      {doc.error && <div className="notice err" role="alert"><div className="grow"><b>Processing failed.</b> {doc.error} Use Reprocess after fixing the file, or delete it.</div></div>}

      <div className="split">
        <section aria-label="Source document">
          <div className="tabs" role="tablist">{(Object.keys(TABS) as (keyof typeof TABS)[]).map((t) => <button key={t} role="tab" aria-selected={tab === t} onClick={() => setTab(t)}>{TABS[t]}</button>)}</div>
          {tab === "file" && (renderable ? <div className="viewer" ref={viewerRef}>
              {Array.from({ length: doc.page_count! }, (_, i) => i + 1).map((n) => {
                const mine = multi && inv && inv.page_start !== null && n >= inv.page_start && n <= (inv.page_end ?? inv.page_start);
                return <figure key={n} data-page={n} className={mine ? "on" : ""}>
                  <img src={`/api/documents/${id}/pages/${n}/image`} alt={`Page ${n} of ${doc.original_name}`} loading="lazy" width={1100} height={1556} />
                  <figcaption>page {n}{mine ? `, ${inv.invoice_number ?? "selected record"}` : ""}</figcaption>
                </figure>;
              })}
              <div className="row" style={{ justifyContent: "center" }}><a className="btn sm" href={api.fileUrl(id)} target="_blank" rel="noreferrer">Open the original file</a></div>
            </div>
            : <pre className="text">{pages.map((p) => `${p.label || `Page ${p.page_no}`}\n${p.text}`).join("\n\n") || (live ? "Reading the document…" : "No preview available for this file.")}</pre>)}
          {tab === "text" && <div>
            {pages.map((p) => <div key={p.page_no}>
              <div className="page-meta"><span className="ink">{p.label || `Page ${p.page_no}`}</span>
                <span className="tag">{METHOD[p.method] ?? p.method}</span>
                {p.ocr_confidence !== null && !["text_layer", "spreadsheet"].includes(p.method) && <span className="tag">OCR confidence {p.ocr_confidence.toFixed(0)}</span>}</div>
              <pre className="text" style={{ maxHeight: 420 }}>{p.text || "(no text on this page)"}</pre></div>)}
            {!pages.length && <div className="empty">{live ? "Text appears here once the pages are read." : "No text was extracted."}</div>}
          </div>}
          {tab === "json" && <pre className="text">{JSON.stringify(doc.invoices.map(({ issues, corrections, field_confidence, ...r }) => ({ ...r, issues: issues.filter((i) => !i.resolved).map((i) => i.code) })), null, 2)}</pre>}
          {tab === "history" && <ol className="events">{doc.events.map((e, n) => <li key={n}>
            <time dateTime={e.created_at}>{new Date(e.created_at).toLocaleTimeString()}</time>
            <div><span className="ink">{e.stage}</span> <Status s={e.status === "ok" ? "completed" : e.status === "error" ? "failed" : e.status} />{e.duration_ms !== null && <span className="tag"> {fmtDuration(e.duration_ms)}</span>}
              {e.message && <pre>{e.message.slice(0, 700)}</pre>}</div></li>)}</ol>}
        </section>

        <section aria-label="Extracted data">
          {multi && <>
            <div className="section"><h3>{doc.invoices.length} records in this {sheet ? "spreadsheet" : "file"}</h3></div>
            <div className="records">
              {doc.invoices.map((x, n) => (
                <button key={x.id} aria-current={n === sel} onClick={() => setSel(n)}>
                  <span className="mono ink" style={{ overflowWrap: "anywhere" }}>{x.invoice_number ?? "no number"}</span>
                  <span className="num">{money(x.total, x.currency)}</span>
                  <Status s={x.review_status} />
                </button>))}
            </div>
          </>}
          {inv ? <InvoiceEditor key={inv.id} inv={inv} onSaved={replace} />
            : <div className="empty"><h3>{doc.status === "failed" ? "Nothing was extracted" : live ? "Extracting…" : "No invoice found in this file"}</h3>
                {doc.status === "completed" && "Its text is still indexed, so it shows up in search."}</div>}
        </section>
      </div>
    </>
  );
}
