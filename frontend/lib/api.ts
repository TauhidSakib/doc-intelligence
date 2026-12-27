// Same-origin calls to the Next.js proxy (app/api/[...path]/route.ts), which adds the API key server-side.
export const API_URL = "";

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
  fileUrl: (id: string) => `${API_URL}/api/documents/${id}/file`,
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
  search: (params: Record<string, string>) => req<{ mode: string; total: number; hits: SearchHit[] }>(`/api/search?${new URLSearchParams(params)}`),
  crossCheck: () => req<CrossReport>("/api/cross-verification"),
  exportUrl: () => `${API_URL}/api/export/invoices.csv`,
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
