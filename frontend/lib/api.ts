// Same-origin calls to the Next.js proxy (app/api/[...path]/route.ts), which adds the API key server-side.
export const API_URL = "";
// Static read-only demo (GitHub Pages): reads, from public/demo/, real API responses saved by scripts/demo_snapshot.py.
export const DEMO = process.env.NEXT_PUBLIC_DEMO === "1";
export const BASE = process.env.NEXT_PUBLIC_BASE_PATH || "";
export const DEMO_READONLY = "This is the read-only demo. Run the full stack locally (see the README) to upload, edit or reprocess";
const SEARCH_EXAMPLES = ["medical supplies", "cloud hosting", "laptop stand", "office furniture"];

/** map an API path to its saved snapshot file */
function demoPath(path: string): string {
  const [p, qs] = path.split("?");
  const q = new URLSearchParams(qs || "");
  if (p === "/api/documents") return "documents.json";
  if (p === "/api/review-queue") return "review-queue.json";
  if (p === "/api/cross-verification") return "cross-verification.json";
  if (p === "/api/stats") return "stats.json";
  if (p === "/api/export/invoices.csv") return "invoices.csv";
  let m = p.match(/^\/api\/documents\/([^/]+)$/);
  if (m) return `documents/${m[1]}.json`;
  m = p.match(/^\/api\/documents\/([^/]+)\/pages$/);
  if (m) return `documents/${m[1]}/pages.json`;
  return p.replace(/^\/api\//, "");
}

/** search in the demo: the saved backend results for the example queries; other queries are a plain word match in the browser */
async function demoSearch(params: Record<string, string>): Promise<{ mode: string; total: number; hits: SearchHit[] }> {
  const q = (params.q || "").trim(), mode = params.mode || "hybrid", scope = params.scope || "all";
  const filtered = Object.keys(params).some((k) => !["q", "mode", "scope"].includes(k));
  if (!filtered && (q === "" || SEARCH_EXAMPLES.includes(q.toLowerCase())))
    return demoJson(`search/${mode}__${scope}__${q.toLowerCase().replace(/ /g, "_")}.json`);
  const words = q.toLowerCase().split(/\s+/).filter(Boolean);
  const docs = await demoJson<Doc[]>("documents.json");
  const hits: SearchHit[] = [];
  for (const d of docs) {
    const detail = await demoJson<DocDetail>(`documents/${d.id}.json`);
    if (scope !== "pages") for (const inv of detail.invoices) {
      const hay = [inv.invoice_number, inv.supplier_name, inv.customer_name, ...inv.line_items.map((l) => l.description)].join(" ").toLowerCase();
      const okF = (!params.supplier || (inv.supplier_name || "").toLowerCase().includes(params.supplier.toLowerCase()))
        && (!params.currency || (inv.currency || "").toLowerCase() === params.currency.toLowerCase())
        && (!params.status || inv.review_status === params.status)
        && (!params.date_from || (inv.invoice_date || "") >= params.date_from) && (!params.date_to || (inv.invoice_date || "9") <= params.date_to)
        && (!params.min_total || (inv.total ?? -Infinity) >= +params.min_total) && (!params.max_total || (inv.total ?? Infinity) <= +params.max_total);
      const n = words.filter((w) => hay.includes(w)).length;
      if (okF && (words.length === 0 || n > 0)) hits.push({ kind: "invoice", score: words.length ? n / words.length : 1, document_id: d.id, document_name: d.original_name, page_no: null, snippet: null,
        invoice: { id: inv.id, invoice_number: inv.invoice_number, invoice_date: inv.invoice_date, supplier_name: inv.supplier_name, customer_name: inv.customer_name, currency: inv.currency, total: inv.total, overall_confidence: inv.overall_confidence, review_status: inv.review_status, source_kind: inv.source_kind } });
    }
    if (scope !== "invoices" && words.length && !filtered && d.page_count) {
      const pages = await demoJson<Page[]>(`documents/${d.id}/pages.json`);
      for (const pg of pages) {
        const low = pg.text.toLowerCase(), at = words.map((w) => low.indexOf(w)).filter((i) => i >= 0);
        if (!at.length) continue;
        const from = Math.max(0, Math.min(...at) - 60);
        let snip = pg.text.slice(from, from + 220);
        for (const w of words) snip = snip.replace(new RegExp(w.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"), "gi"), (x) => `«${x}»`);
        hits.push({ kind: "page", score: at.length / words.length, document_id: d.id, document_name: d.original_name, page_no: pg.page_no, snippet: snip, invoice: null });
      }
    }
  }
  hits.sort((a, b) => b.score - a.score);
  return { mode: "demo-word-match", total: hits.length, hits };
}

async function demoJson<T>(rel: string): Promise<T> {
  const r = await fetch(`${BASE}/demo/${rel}`);
  if (!r.ok) throw new Error(`${r.status} ${r.statusText}`);
  return r.json();
}

export type Issue = { id: number; code: string; severity: "error" | "warning" | "info"; field: string | null; message: string; details: Record<string, unknown>; resolved: boolean };
export type LineItem = { description: string | null; quantity: number | null; unit_price: number | null; amount: number | null };
export type Correction = { field: string; old_value: string | null; new_value: string | null; corrected_by: string; created_at: string };
export type Invoice = {
  id: string; document_id: string; source_kind: "document" | "register"; page_start: number | null; page_end: number | null; row_ref: string | null;
  invoice_number: string | null; invoice_date: string | null; supplier_name: string | null; customer_name: string | null; currency: string | null;
  subtotal: number | null; tax: number | null; total: number | null; line_items: LineItem[];
  field_confidence: Record<string, { score: number; reasons: string[] }>; overall_confidence: number | null; extractor: string | null;
  review_status: string; issues: Issue[]; corrections: Correction[];
};
export type Doc = {
  id: string; original_name: string; file_type: string; mime_type: string | null; size_bytes: number; status: string; progress: number;
  stage: string | null; error: string | null; page_count: number | null; attempts: number; processing_ms: number | null; duplicate_of: string | null;
  created_at: string; updated_at: string; invoice_count: number; issue_count: number;
};
export type DocDetail = Doc & { invoices: Invoice[]; events: { stage: string; status: string; message: string | null; duration_ms: number | null; created_at: string }[] };
export type Page = { page_no: number; label: string | null; method: string; ocr_confidence: number | null; text: string };
export type Stats = { documents: Record<string, number>; invoices: number; needs_review: number; open_issues: number; issues_by_code: Record<string, number>; avg_processing_ms: number | null; extra: Record<string, number> };

async function req<T>(path: string, init: RequestInit = {}): Promise<T> {
  if (DEMO) {
    if (init.method && init.method !== "GET") throw new Error(DEMO_READONLY);
    return demoJson<T>(demoPath(path));
  }
  const r = await fetch(`${API_URL}${path}`, { ...init, cache: "no-store" });
  if (!r.ok) {
    let msg = `${r.status} ${r.statusText}`;
    try { const j = await r.json(); msg = typeof j.detail === "string" ? j.detail : JSON.stringify(j.detail); } catch {}
    throw new Error(msg);
  }
  return r.status === 204 ? (undefined as T) : r.json();
}

export const api = {
  stats: () => req<Stats>("/api/stats"),
  documents: (limit = 500, offset = 0) => req<Doc[]>(`/api/documents?limit=${limit}&offset=${offset}`),
  /** newest first; the API pages at 500, so fetch as many pages as needed for `max` documents */
  documentsUpTo: async (max: number) => {
    const out: Doc[] = [];
    while (out.length < max) {
      const n = Math.min(500, max - out.length);
      const page = await req<Doc[]>(`/api/documents?limit=${n}&offset=${out.length}`);
      out.push(...page);
      if (page.length < n) break;
    }
    return out;
  },
  document: (id: string) => req<DocDetail>(`/api/documents/${id}`),
  pages: (id: string) => req<Page[]>(`/api/documents/${id}/pages`),
  fileUrl: (id: string, name = "") => DEMO ? `${BASE}/demo/documents/${id}/file${(name.match(/\.[^.]+$/) || [""])[0]}` : `${API_URL}/api/documents/${id}/file`,
  pageImage: (id: string, n: number) => DEMO ? `${BASE}/demo/documents/${id}/pages/${n}.png` : `/api/documents/${id}/pages/${n}/image`,
  health: () => fetch(DEMO ? `${BASE}/demo/health.json` : "/health", { cache: "no-store" }),
  upload: (files: File[]) => {
    const fd = new FormData();
    files.forEach((f) => fd.append("files", f));
    return req<{ accepted: Doc[]; rejected: { filename: string; reason: string }[] }>("/api/documents", { method: "POST", body: fd });
  },
  loadSamples: () => req<{ accepted: Doc[]; rejected: { filename: string; reason: string }[] }>("/api/documents/samples", { method: "POST" }),
  reprocess: (id: string) => req<Doc>(`/api/documents/${id}/reprocess`, { method: "POST" }),
  reprocessFailed: () => req<{ requeued: number }>(`/api/documents/reprocess-failed`, { method: "POST" }),
  remove: (id: string) => req<void>(`/api/documents/${id}`, { method: "DELETE" }),
  correct: (id: string, body: Record<string, unknown>) =>
    req<Invoice>(`/api/invoices/${id}`, { method: "PATCH", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) }),
  resolveIssue: (id: number) => req<{ id: number; resolved: boolean; review_status: string }>(`/api/issues/${id}/resolve`, { method: "POST" }),
  reviewQueue: () => req<Invoice[]>("/api/review-queue?limit=500"),
  search: (params: Record<string, string>) => DEMO ? demoSearch(params) : req<{ mode: string; total: number; hits: SearchHit[] }>(`/api/search?${new URLSearchParams(params)}`),
  crossCheck: () => req<CrossReport>("/api/cross-verification"),
  exportUrl: () => DEMO ? `${BASE}/demo/invoices.csv` : `${API_URL}/api/export/invoices.csv`,
  /** download a file through the proxy; throws (instead of saving an error page) when the API refuses */
  download: async (path: string, filename: string) => {
    const r = await fetch(`${API_URL}${path}`, { cache: "no-store" });
    if (!r.ok) throw new Error(`${r.status} ${r.statusText}`);
    const url = URL.createObjectURL(await r.blob());
    const a = document.createElement("a");
    a.href = url; a.download = filename; document.body.appendChild(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  },
};

export type SearchHit = {
  kind: "invoice" | "page"; score: number; document_id: string; document_name: string; page_no: number | null; snippet: string | null;
  invoice: { id: string; invoice_number: string | null; invoice_date: string | null; supplier_name: string | null; customer_name: string | null; currency: string | null; total: number | null; overall_confidence: number | null; review_status: string; source_kind: string } | null;
};
type Brief = { invoice_id: string; document_id: string; document: string; source_kind: string; file_type: string; invoice_number: string | null; supplier_name: string | null; total: number | null };
export type CrossReport = {
  summary: Record<string, number>;
  pairs: { kind: string; invoice_key: string; status: "match" | "mismatch"; a: Brief; b: Brief; differences: { field: string; a: unknown; b: unknown; difference?: number }[] }[];
  missing_in_register: Brief[]; register_rows_without_document: Brief[];
};

export const money = (v: number | null | undefined, cur?: string | null) =>
  v === null || v === undefined ? "—" : `${cur ? cur + " " : ""}${v.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
export const bytes = (n: number) => (n > 1e6 ? `${(n / 1e6).toFixed(1)} MB` : `${Math.max(1, Math.round(n / 1e3))} KB`);
