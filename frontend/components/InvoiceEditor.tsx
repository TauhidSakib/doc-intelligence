"use client";
import { useEffect, useMemo, useState } from "react";
import { api, Invoice, LineItem, money } from "@/lib/api";
import { IconCheck, IconPlus, IconX } from "./Icons";
import { humanCode, Status } from "./ui";

const FIELDS: [keyof Invoice, string, "text" | "date" | "number"][] = [
  ["invoice_number", "Invoice number", "text"], ["invoice_date", "Invoice date", "date"],
  ["supplier_name", "Supplier", "text"], ["customer_name", "Customer", "text"],
  ["currency", "Currency", "text"], ["subtotal", "Subtotal", "number"],
  ["tax", "Tax", "number"], ["total", "Total", "number"],
];

function Confidence({ c }: { c?: { score: number; reasons: string[] } }) {
  if (!c || c.score === 0) return <span className="c lo" title={c?.reasons.join("\n") || "Not found in the document"}>not found</span>;
  const pct = Math.round(c.score * 100);
  return <span className={`c ${pct >= 85 ? "" : pct >= 60 ? "mid" : "lo"}`} title={c.reasons.join("\n")} aria-label={`Confidence ${pct} percent: ${c.reasons.join(", ")}`}>{pct}</span>;
}

export default function InvoiceEditor({ inv, onSaved }: { inv: Invoice; onSaved: (i: Invoice) => void }) {
  const init = useMemo(() => Object.fromEntries(FIELDS.map(([k]) => [k, inv[k] === null || inv[k] === undefined ? "" : String(inv[k])])), [inv]);
  const [vals, setVals] = useState<Record<string, string>>(init);
  const [items, setItems] = useState<LineItem[]>(inv.line_items);
  const [saving, setSaving] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [note, setNote] = useState<string | null>(null);
  // reset the form only when the stored values change (after a save), not when an issue is dismissed
  const initKey = JSON.stringify(init), itemsKey = JSON.stringify(inv.line_items);
  useEffect(() => { setVals(init); setItems(inv.line_items); }, [initKey, itemsKey]);

  const flagged = new Set(inv.issues.filter((i) => !i.resolved && i.severity === "error").map((i) => i.field));
  const itemsChanged = JSON.stringify(items) !== JSON.stringify(inv.line_items);
  const changed = FIELDS.filter(([k]) => vals[k] !== init[k]).length + (itemsChanged ? 1 : 0);
  const lineSum = items.reduce((s, i) => s + (Number(i.amount) || 0), 0);
  const subMismatch = vals.subtotal !== "" && items.length > 0 && Math.abs(lineSum - Number(vals.subtotal)) > 0.02;
  const open = inv.issues.filter((i) => !i.resolved);
  const order = { error: 0, warning: 1, info: 2 } as const;
  const where = inv.source_kind === "register" ? `Spreadsheet row ${inv.row_ref}`
    : inv.page_start ? `Page ${inv.page_start}${inv.page_end && inv.page_end !== inv.page_start ? `–${inv.page_end}` : ""}` : null;

  async function save(approve: boolean) {
    setSaving(true); setErr(null); setNote(null);
    const body: Record<string, unknown> = { approve };
    for (const [k, , t] of FIELDS) {
      if (vals[k] === init[k]) continue;
      body[k] = vals[k] === "" ? null : t === "number" ? Number(vals[k]) : vals[k];
    }
    if (itemsChanged) body.line_items = items.map((i) => ({ description: i.description, quantity: num(i.quantity), unit_price: num(i.unit_price), amount: num(i.amount) }));
    try {
      const saved = await api.correct(inv.id, body);
      onSaved(saved);
      const blockers = saved.issues.filter((i) => !i.resolved && i.severity === "error");
      if (approve && saved.review_status !== "approved")
        setErr(`${changed ? "Saved, but not approved" : "Not approved"}: fix or dismiss ${blockers.length === 1 ? "this error" : `these ${blockers.length} errors`} first: ${blockers.map((i) => humanCode(i.code)).join(", ") || "see the issues above"}.`);
      else setNote(approve ? "Approved." : "Saved. Validation and cross-checks ran again.");
    } catch (e) { setErr(`Not saved: ${(e as Error).message}. Your edits are still here; try again.`); }
    setSaving(false);
  }

  async function dismiss(issueId: number) {
    setErr(null); setNote(null);
    try {
      const r = await api.resolveIssue(issueId);
      onSaved({ ...inv, review_status: r.review_status, issues: inv.issues.map((x) => (x.id === issueId ? { ...x, resolved: true } : x)) });
    } catch (e) { setErr(`Could not dismiss the issue: ${(e as Error).message}.`); }
  }

  return (
    <div>
      <div className="editor-head">
        <h2>{inv.invoice_number || "Invoice without a number"}</h2>
        <Status s={inv.review_status} />
        <div className="spacer" />
        <span className="small muted">
          {where && <>{where}, </>}confidence <span className="mono ink">{inv.overall_confidence !== null ? Math.round(inv.overall_confidence * 100) : "—"}</span>
        </span>
      </div>

      {open.length > 0 && <ul className="issues" aria-label="Open issues">
        {[...open].sort((a, b) => order[a.severity] - order[b.severity]).map((i) => (
          <li key={i.id}>
            <Status s={i.severity} />
            <div><span className="code">{humanCode(i.code)}</span>{i.field && <span className="xs muted"> in {i.field.replace(/_/g, " ")}</span>}<div className="msg">{i.message}</div></div>
            <button className="btn quiet sm" onClick={() => dismiss(i.id)}>Dismiss</button>
          </li>
        ))}
      </ul>}

      <div className="fields">
        {FIELDS.map(([k, label, t]) => (
          <div key={k} className="fld">
            <div className="fld-top"><label htmlFor={`${inv.id}-${k}`}>{label}</label><Confidence c={inv.field_confidence[k as string]} /></div>
            <input id={`${inv.id}-${k}`} type={t === "number" ? "number" : t} step={t === "number" ? "0.01" : undefined}
              className={`${vals[k] !== init[k] ? "changed" : ""} ${flagged.has(k as string) ? "flag" : ""}`}
              aria-invalid={flagged.has(k as string) || undefined}
              value={vals[k]} placeholder="Not in document" onChange={(e) => setVals({ ...vals, [k]: e.target.value })} />
          </div>
        ))}
      </div>

      <div className="section" style={{ marginTop: "var(--s4)" }}>
        <h3>Line items</h3>
        <span className="small muted">sum <span className="mono ink">{money(lineSum)}</span></span>
        {subMismatch && <span className="status err">Does not match subtotal {money(Number(vals.subtotal))}</span>}
        <div className="spacer" />
        <button className="btn sm" onClick={() => setItems([...items, { description: "", quantity: null, unit_price: null, amount: null }])}><IconPlus size={13} />Add line</button>
      </div>
      <div className="table-wrap">
        <table className="items">
          <thead><tr><th>Description</th><th className="num" style={{ width: 84 }}>Qty</th><th className="num" style={{ width: 110 }}>Unit price</th><th className="num" style={{ width: 120 }}>Amount</th><th style={{ width: 34 }}><span className="sr-only">Remove</span></th></tr></thead>
          <tbody>
            {items.map((it, n) => (
              <tr key={n}>
                <td><input aria-label={`Line ${n + 1} description`} value={it.description ?? ""} onChange={(e) => setItems(upd(items, n, { description: e.target.value }))} /></td>
                <td><input className="n" aria-label={`Line ${n + 1} quantity`} type="number" value={it.quantity ?? ""} onChange={(e) => setItems(upd(items, n, { quantity: e.target.value as unknown as number }))} /></td>
                <td><input className="n" aria-label={`Line ${n + 1} unit price`} type="number" step="0.01" value={it.unit_price ?? ""} onChange={(e) => setItems(upd(items, n, { unit_price: e.target.value as unknown as number }))} /></td>
                <td><input className="n" aria-label={`Line ${n + 1} amount`} type="number" step="0.01" value={it.amount ?? ""} onChange={(e) => setItems(upd(items, n, { amount: e.target.value as unknown as number }))} /></td>
                <td><button className="btn quiet icon" aria-label={`Remove line ${n + 1}`} onClick={() => setItems(items.filter((_, j) => j !== n))}><IconX size={13} /></button></td>
              </tr>
            ))}
            {!items.length && <tr><td colSpan={5} className="small muted" style={{ padding: "var(--s3) 0" }}>No line items were found. Add them from the original if this invoice needs them.</td></tr>}
          </tbody>
        </table>
      </div>

      <div className="savebar">
        {changed ? <>
          <button className="btn primary" disabled={saving} onClick={() => save(false)}>{saving ? "Saving…" : `Save ${changed} ${changed === 1 ? "change" : "changes"}`}</button>
          <button className="btn" disabled={saving} onClick={() => save(true)}><IconCheck size={14} />Save and approve</button>
        </> : <button className="btn primary" disabled={saving || inv.review_status === "approved"} onClick={() => save(true)}><IconCheck size={14} />{inv.review_status === "approved" ? "Approved" : "Approve as extracted"}</button>}
        <span className="small muted">Saving re-runs validation and cross-checks.</span>
        {err && <span className="small err-text" role="alert" style={{ flexBasis: "100%" }}>{err}</span>}
        {!err && note && <span className="small muted" role="status" style={{ flexBasis: "100%" }}>{note}</span>}
      </div>

      {inv.corrections.length > 0 && <details style={{ marginTop: "var(--s3)" }}>
        <summary>Correction history ({inv.corrections.length})</summary>
        <table style={{ marginTop: "var(--s1)" }}><tbody>{inv.corrections.map((c, n) => (
          <tr key={n}><td className="xs muted">{new Date(c.created_at).toLocaleString()}</td><td className="mono">{c.field}</td>
            <td><span className="diff"><s>{c.old_value ?? "empty"}</s> to <b>{c.new_value ?? "empty"}</b></span></td><td className="xs muted">{c.corrected_by}</td></tr>))}
        </tbody></table>
      </details>}
    </div>
  );
}

const num = (v: unknown) => (v === "" || v === null || v === undefined ? null : Number(v));
function upd(items: LineItem[], n: number, patch: Partial<LineItem>) { return items.map((it, j) => (j === n ? { ...it, ...patch } : it)); }
