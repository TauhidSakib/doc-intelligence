"use client";
import Link from "next/link";
import { useEffect, useState } from "react";
import { SkeletonRows, Status } from "@/components/ui";
import { api, CrossReport, money } from "@/lib/api";

const fmt = (v: unknown) => (typeof v === "number" ? money(v) : String(v ?? "empty"));
const KIND: Record<string, string> = { "document-register": "PDF and register", "document-document": "PDF and PDF", "register-register": "Register and register" };

export default function CrossCheck() {
  const [r, setR] = useState<CrossReport | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [kind, setKind] = useState("");
  const [only, setOnly] = useState(true);
  const load = () => api.crossCheck().then((x) => { setR(x); setErr(null); }).catch((e) => setErr((e as Error).message));
  useEffect(() => { load(); }, []);
  const s = r?.summary;
  const pairs = (r?.pairs ?? []).filter((p) => (!kind || p.kind === kind) && (!only || p.status === "mismatch"));
  const agree = s && s.pairs ? ((100 * s.matches) / s.pairs).toFixed(1) : null;

  return (
    <>
      <header className="head">
        <div className="grow">
          <h1>Cross-check</h1>
          <p>When one invoice appears in more than one source, such as a re-sent PDF or a row in the accounts-payable register, the copies are compared field by field. Copies are paired on the normalised invoice number and a similar supplier name.</p>
        </div>
      </header>

      {err && <div className="notice err" role="alert"><div className="grow">The cross-check report could not be loaded ({err}).</div><button className="btn sm" onClick={load}>Try again</button></div>}

      <dl className="metrics" style={{ marginTop: 0, marginBottom: "var(--s5)" }}>
        <div><dt>Pairs compared</dt><dd>{s ? s.pairs : "–"}</dd></div>
        <div><dt>Copies agree</dt><dd>{agree ?? "–"}<small>{agree ? "%" : ""}</small></dd></div>
        <div><dt>Pairs with differences</dt><dd style={{ color: s?.mismatches ? "var(--err)" : undefined }}>{s ? s.mismatches : "–"}</dd></div>
        <div><dt>Invoices not in register</dt><dd>{s ? s.documents_missing_in_register : "–"}</dd></div>
        <div><dt>Register rows without invoice</dt><dd>{s ? s.register_rows_without_document : "–"}</dd></div>
      </dl>

      <div className="section">
        <div className="tabs" role="tablist" aria-label="Pair type" style={{ flex: 1 }}>
          {[["", "All pairs", s?.pairs], ["document-register", "PDF and register", s?.document_register_pairs], ["document-document", "PDF and PDF", s?.document_document_pairs]].map(([v, l, n]) =>
            <button key={String(v)} role="tab" aria-selected={kind === v} onClick={() => setKind(String(v))}>{l}<span className="n">{n ?? 0}</span></button>)}
        </div>
        <label className="row small" style={{ gap: "var(--s1)", cursor: "pointer" }}><input type="checkbox" checked={only} onChange={(e) => setOnly(e.target.checked)} />Only pairs with differences</label>
      </div>

      <div className="table-wrap">
        <table>
          <thead><tr><th>Invoice</th><th>Sources</th><th>First copy</th><th>Second copy</th><th>Result</th></tr></thead>
          <tbody>
            {!r && !err && <SkeletonRows cols={5} />}
            {pairs.map((p, n) => (
              <tr key={n}>
                <td className="name mono">{p.a.invoice_number}</td>
                <td className="small muted" style={{ whiteSpace: "nowrap" }}>{KIND[p.kind] || p.kind}</td>
                <td><Link href={`/documents/${p.a.document_id}`} className="small" style={{ overflowWrap: "anywhere" }}>{p.a.document}</Link><div className="sub-line">{p.a.supplier_name}, <span className="mono">{money(p.a.total)}</span></div></td>
                <td><Link href={`/documents/${p.b.document_id}`} className="small" style={{ overflowWrap: "anywhere" }}>{p.b.document}</Link><div className="sub-line">{p.b.supplier_name}, <span className="mono">{money(p.b.total)}</span></div></td>
                <td><Status s={p.status} />
                  {p.differences.map((d, j) => <div key={j} className="small" style={{ marginTop: "var(--s0)" }}><span className="ink">{d.field.replace(/_/g, " ")}</span>: <span className="mono">{fmt(d.a)}</span> <span className="muted">vs</span> <span className="mono">{fmt(d.b)}</span>{d.difference !== undefined ? <span className="err-text mono"> (diff {money(d.difference)})</span> : null}</div>)}</td>
              </tr>))}
            {r && !pairs.length && <tr><td colSpan={5}><div className="empty"><h3>{only && r.pairs.length ? "No differences found" : "Nothing to compare yet"}</h3>{only && r.pairs.length ? "Every copy agrees with its counterpart. Untick the filter to see all pairs." : "Upload invoice PDFs together with an accounts-payable register (XLSX or CSV)."}</div></td></tr>}
          </tbody>
        </table>
      </div>

      {r && (r.missing_in_register.length > 0 || r.register_rows_without_document.length > 0) && <div className="split" style={{ marginTop: "var(--s5)" }}>
        <section>
          <div className="section"><h2>Invoices missing from the register</h2></div>
          <div className="table-wrap"><table><tbody>{r.missing_in_register.slice(0, 50).map((b, n) => <tr key={n}><td className="mono ink">{b.invoice_number}</td><td className="small">{b.supplier_name}</td><td className="num">{money(b.total)}</td><td><Link href={`/documents/${b.document_id}`} className="xs">{b.document}</Link></td></tr>)}</tbody></table></div>
          {!r.missing_in_register.length && <p className="small muted">Every invoice with a matching supplier is in the register.</p>}
        </section>
        <section>
          <div className="section"><h2>Register rows without an invoice</h2></div>
          <div className="table-wrap"><table><tbody>{r.register_rows_without_document.slice(0, 50).map((b, n) => <tr key={n}><td className="mono ink">{b.invoice_number}</td><td className="small">{b.supplier_name}</td><td className="num">{money(b.total)}</td></tr>)}</tbody></table></div>
          {!r.register_rows_without_document.length && <p className="small muted">Every register row has a matching invoice.</p>}
        </section>
      </div>}
    </>
  );
}
