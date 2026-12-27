"use client";
import Link from "next/link";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { IconDownload, IconRefresh, IconTrash, IconUpload, IconX } from "@/components/Icons";
import { CountUp, DocStack, PipelineSteps } from "@/components/Motion";
import { fmtDuration, SkeletonRows, Sort, SortTh, Status } from "@/components/ui";
import { api, bytes, Doc, Stats } from "@/lib/api";

const ACCEPT = ".pdf,.jpg,.jpeg,.png,.tif,.tiff,.xlsx,.xls,.csv";
const FILTERS = [["", "All"], ["processing", "In progress"], ["needs_review", "Needs review"], ["completed", "Completed"], ["failed", "Failed"]] as const;
type Key = "name" | "status" | "pages" | "invoices" | "errors" | "time" | "added";
type Notice = { tone: "ok" | "err"; text: string; detail?: string[] } | null;

const ext = (d: Doc) => {
  const m = d.original_name.match(/\.([a-z0-9]+)$/i);
  return m ? m[1].toLowerCase() : d.file_type;
};

export default function Documents() {
  const [docs, setDocs] = useState<Doc[] | null>(null);
  const [stats, setStats] = useState<Stats | null>(null);
  const [over, setOver] = useState(false);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState<Notice>(null);
  const [filter, setFilter] = useState("");
  const [q, setQ] = useState("");
  const [sort, setSort] = useState<Sort<Key>>({ key: "added", dir: "descending" });
  const [err, setErr] = useState<string | null>(null);
  const [limit, setLimit] = useState(500);
  const input = useRef<HTMLInputElement>(null);

  const load = useCallback(async () => {
    try {
      const [d, s] = await Promise.all([api.documentsUpTo(limit), api.stats()]);
      setDocs(d); setStats(s); setErr(null);
    } catch (e) { setErr((e as Error).message); }
  }, [limit]);
  const act = async (fn: () => Promise<unknown>, what: string) => {
    try { await fn(); } catch (e) { setNotice({ tone: "err", text: `${what} failed: ${(e as Error).message}.` }); }
    load();
  };
  useEffect(() => { load(); }, [load]);
  useEffect(() => {
    const live = docs?.some((d) => d.status === "queued" || d.status === "processing");
    const t = setInterval(load, live ? 2000 : 8000);
    return () => clearInterval(t);
  }, [docs, load]);

  async function upload(files: FileList | File[] | null | "samples") {
    if (!files || (files !== "samples" && !files.length)) return;
    setBusy(true); setNotice(null);
    try {
      const r = files === "samples" ? await api.loadSamples() : await api.upload(Array.from(files));
      setNotice({
        tone: r.rejected.length ? "err" : "ok",
        text: `${r.accepted.length} ${r.accepted.length === 1 ? "file" : "files"} queued for processing.${r.rejected.length ? ` ${r.rejected.length} rejected:` : ""}`,
        detail: r.rejected.map((x) => `${x.filename}: ${x.reason}`),
      });
      await load();
    } catch (e) {
      setNotice({ tone: "err", text: `Upload failed: ${(e as Error).message}. Check that the API is running, then try again.` });
    }
    setBusy(false);
  }

  async function downloadCsv() {
    try { await api.download(api.exportUrl(), "invoices.csv"); }
    catch (e) { setNotice({ tone: "err", text: `Export failed: ${(e as Error).message}. Check that the API is running, then try again.` }); }
  }

  const counts = useMemo(() => {
    const st = stats?.documents;  // server totals, so the tabs stay right when only the newest documents are listed
    if (st) return { "": st.total ?? 0, processing: (st.processing ?? 0) + (st.queued ?? 0), needs_review: st.needs_review ?? 0, completed: st.completed ?? 0, failed: st.failed ?? 0 } as Record<string, number>;
    const c: Record<string, number> = { "": docs?.length ?? 0, processing: 0, needs_review: 0, completed: 0, failed: 0 };
    docs?.forEach((d) => { c[d.status === "queued" ? "processing" : d.status] = (c[d.status === "queued" ? "processing" : d.status] || 0) + 1; });
    return c;
  }, [docs, stats]);

  const shown = useMemo(() => {
    const val = (d: Doc): string | number => ({
      name: d.original_name.toLowerCase(), status: d.status, pages: d.page_count ?? -1, invoices: d.invoice_count,
      errors: d.issue_count, time: d.processing_ms ?? -1, added: d.created_at,
    })[sort.key];
    return (docs ?? [])
      .filter((d) => !filter || (filter === "processing" ? d.status === "processing" || d.status === "queued" : d.status === filter))
      .filter((d) => !q || d.original_name.toLowerCase().includes(q.toLowerCase()))
      .sort((a, b) => { const x = val(a), y = val(b); const r = x < y ? -1 : x > y ? 1 : 0; return sort.dir === "ascending" ? r : -r; });
  }, [docs, filter, q, sort]);

  const s = stats?.documents;
  const total = s?.total ?? 0;
  const segs: [string, string, number][] = [
    ["k-ok", "Completed", s?.completed ?? 0], ["k-warn", "Needs review", s?.needs_review ?? 0],
    ["k-run", "In progress", (s?.processing ?? 0) + (s?.queued ?? 0)], ["k-err", "Failed", s?.failed ?? 0],
  ];
  const straight = stats && stats.invoices ? (100 * (1 - stats.needs_review / stats.invoices)).toFixed(1) : null;
  const failed = counts.failed;

  return (
    <>
      <header className="head">
        <div className="grow">
          <h1>Documents</h1>
          <p>Every upload is read, extracted and checked against its own arithmetic. Anything that does not add up goes to the review queue.</p>
        </div>
        <div className="row">
          <button className="btn quiet" onClick={() => upload("samples")} disabled={busy}>Load sample set</button>
          <button className="btn" onClick={downloadCsv}><IconDownload size={15} />Export CSV</button>
          {failed > 0 && <button className="btn" onClick={() => act(async () => { const r = await api.reprocessFailed(); setNotice({ tone: "ok", text: `${r.requeued} failed ${r.requeued === 1 ? "job" : "jobs"} queued again.` }); }, "Retry")}><IconRefresh size={15} />Retry {failed} failed</button>}
          <button className="btn primary" onClick={() => input.current?.click()} disabled={busy}><IconUpload size={15} />{busy ? "Uploading…" : "Upload files"}</button>
        </div>
      </header>

      {err && <div className="notice err" role="alert"><div className="grow">The API is not reachable ({err}). Start it with <span className="mono">docker compose up -d</span>; this page retries automatically.</div></div>}

      <section className="ledger" aria-labelledby="ledger-h">
        <h2 id="ledger-h" className="sr-only">Pipeline status</h2>
        <div className="ledger-bar" role="img" aria-label={segs.map(([, l, n]) => `${l} ${n}`).join(", ")}>
          {total ? segs.filter(([, , n]) => n > 0).map(([k, l, n]) => <span key={l} className={k} style={{ flexGrow: n }} title={`${l}: ${n}`} />) : null}
        </div>
        <div className="ledger-keys">
          {segs.map(([k, l, n]) => <span key={l}><i className={k} />{l} <b>{stats ? n : "–"}</b></span>)}
        </div>
        <dl className="metrics">
          <div><dt>Documents</dt><dd>{stats ? <CountUp value={total} /> : "–"}</dd></div>
          <div><dt>Pages read</dt><dd>{stats ? <CountUp value={stats.extra.pages ?? 0} /> : "–"}</dd></div>
          <div><dt>Invoices extracted</dt><dd>{stats ? <CountUp value={stats.invoices} /> : "–"}</dd></div>
          <div><dt>Passed without review</dt><dd>{straight ? <CountUp value={Number(straight)} decimals={1} /> : "–"}<small>{straight ? "%" : ""}</small></dd></div>
          <div><dt>Mean time per document</dt><dd>{stats?.avg_processing_ms ? <CountUp value={stats.avg_processing_ms / 1000} decimals={1} /> : "–"}<small>{stats?.avg_processing_ms ? "s" : ""}</small></dd></div>
        </dl>
      </section>

      <div className={`drop ${over ? "over" : ""} ${busy ? "busy" : ""}`}
        onDragOver={(e) => { e.preventDefault(); setOver(true); }} onDragLeave={() => setOver(false)}
        onDrop={(e) => { e.preventDefault(); setOver(false); upload(e.dataTransfer.files); }}>
        <input ref={input} type="file" multiple accept={ACCEPT} hidden onChange={(e) => { upload(e.target.files); e.target.value = ""; }} />
        <IconUpload size={20} />
        <div className="grow">
          <div className="t">{busy ? "Uploading…" : "Drop files here to process them"}</div>
          <div className="small muted">PDF (digital or scanned), JPG, PNG, TIFF, XLSX, XLS or CSV. Up to 50 files at a time.</div>
        </div>
        <button className="btn" onClick={() => input.current?.click()} disabled={busy}>Choose files</button>
      </div>

      {notice && <div className={`notice ${notice.tone}`} role={notice.tone === "err" ? "alert" : "status"}>
        <div className="grow">{notice.text}{notice.detail?.length ? <ul style={{ margin: "4px 0 0", paddingLeft: 18 }}>{notice.detail.map((d) => <li key={d} className="small">{d}</li>)}</ul> : null}</div>
        <button className="btn quiet icon" aria-label="Dismiss" onClick={() => setNotice(null)}><IconX size={14} /></button>
      </div>}

      <div className="section">
        <div className="tabs" role="tablist" aria-label="Filter by status" style={{ flex: 1, minWidth: 0 }}>
          {FILTERS.map(([v, l]) => <button key={v} role="tab" aria-selected={filter === v} onClick={() => setFilter(v)}>{l}<span className="n">{counts[v] ?? 0}</span></button>)}
        </div>
        <label className="sr-only" htmlFor="doc-filter">Filter by file name</label>
        <input id="doc-filter" placeholder="Filter by file name" value={q} onChange={(e) => setQ(e.target.value)} style={{ width: 240 }} />
      </div>

      <div className="table-wrap">
        <table>
          <thead><tr>
            <SortTh k="name" label="Document" sort={sort} onSort={setSort} />
            <SortTh k="status" label="Status" sort={sort} onSort={setSort} />
            <SortTh k="pages" label="Pages" sort={sort} onSort={setSort} num className="hide-sm" />
            <SortTh k="invoices" label="Invoices" sort={sort} onSort={setSort} num />
            <SortTh k="errors" label="Errors" sort={sort} onSort={setSort} num />
            <SortTh k="time" label="Time" sort={sort} onSort={setSort} num className="hide-sm" />
            <SortTh k="added" label="Added" sort={sort} onSort={setSort} num className="hide-sm" />
            <th><span className="sr-only">Actions</span></th>
          </tr></thead>
          <tbody>
            {!docs && !err && <SkeletonRows cols={8} />}
            {shown.map((d, i) => {
              const live = d.status === "processing" || d.status === "queued";
              return (
                <tr key={d.id} className={live ? "is-live" : undefined} style={{ ["--i" as string]: Math.min(i, 14) }}>
                  <td style={{ maxWidth: 420 }}>
                    <Link href={`/documents/${d.id}`} className="name">{d.original_name}</Link>
                    <div className="sub-line"><span className="tag">.{ext(d)}</span> {bytes(d.size_bytes)}{d.duplicate_of ? ", identical file seen before" : ""}</div>
                    {d.error && <div className="sub-line err-text">{d.error}</div>}
                  </td>
                  <td>
                    <Status key={d.status} s={d.status} />
                    {d.status === "processing" && <><PipelineSteps stage={d.stage} label={d.original_name} /><div className="bar" role="progressbar" aria-valuenow={Math.round(d.progress * 100)} aria-valuemin={0} aria-valuemax={100} aria-label={`Progress for ${d.original_name}`}><div style={{ transform: `scaleX(${Math.max(0.04, d.progress)})` }} /></div>
                      <div className="sub-line">{d.stage}</div></>}
                  </td>
                  <td className="num hide-sm">{d.page_count ?? "—"}</td>
                  <td className="num">{d.invoice_count}</td>
                  <td className="num" style={{ color: d.issue_count ? "var(--err)" : "var(--muted)" }}>{d.issue_count}</td>
                  <td className="num muted hide-sm">{fmtDuration(d.processing_ms)}</td>
                  <td className="num muted xs hide-sm"><time dateTime={d.created_at} title={new Date(d.created_at).toLocaleString()}>{new Date(d.created_at).toLocaleDateString(undefined, { month: "short", day: "numeric" })} {new Date(d.created_at).toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit" })}</time></td>
                  <td className="actions">
                    {!live && d.file_type !== "unknown" && <button className="btn quiet icon" aria-label={`Reprocess ${d.original_name}`} title="Reprocess" onClick={() => act(() => api.reprocess(d.id), `Reprocessing ${d.original_name}`)}><IconRefresh size={15} /></button>}
                    <button className="btn quiet icon danger" aria-label={`Delete ${d.original_name}`} title="Delete" onClick={() => { if (confirm(`Delete ${d.original_name} and its extracted data? This cannot be undone.`)) act(() => api.remove(d.id), `Deleting ${d.original_name}`); }}><IconTrash size={15} /></button>
                  </td>
                </tr>
              );
            })}
            {docs && !shown.length && <tr><td colSpan={8}>
              {docs.length ? <div className="empty"><h3>No documents match</h3>Clear the name filter or pick another status.</div>
                : <div className="empty"><DocStack /><h3>No documents yet</h3>Upload invoices, receipts, scans or an accounts-payable spreadsheet to start.<br /><span className="row" style={{ justifyContent: "center", marginTop: "var(--s3)" }}><button className="btn primary" onClick={() => input.current?.click()}><IconUpload size={15} />Upload files</button><button className="btn" onClick={() => upload("samples")} disabled={busy}>Try the sample set</button></span><small className="muted" style={{ display: "block", marginTop: "var(--s2)" }}>8 synthetic files: digital and multi-invoice PDFs, clean to degraded scans, an invoice whose total is wrong, an AP register and a corrupt file.</small></div>}
            </td></tr>}
          </tbody>
        </table>
      </div>
      {docs && stats && (stats.documents.total ?? 0) > docs.length && docs.length >= limit && <div className="row" style={{ justifyContent: "center", marginTop: "var(--s3)" }}>
        <span className="small muted">Showing the newest {docs.length} of {stats.documents.total} documents.</span>
        <button className="btn sm" onClick={() => setLimit(limit + 500)}>Show 500 more</button>
      </div>}
    </>
  );
}
