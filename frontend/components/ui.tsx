"use client";
import { IconSort } from "./Icons";

/* Status labels: the word carries the meaning; colour only reinforces it. */
const TONE: Record<string, [string, string]> = {
  queued: ["", "Queued"], processing: ["accent", "Processing"], completed: ["ok", "Completed"],
  needs_review: ["warn", "Needs review"], failed: ["err", "Failed"],
  auto_approved: ["ok", "Auto-approved"], approved: ["ok", "Approved"], corrected: ["ok", "Corrected"],
  error: ["err", "Error"], warning: ["warn", "Warning"], info: ["accent", "Note"],
  match: ["ok", "Match"], mismatch: ["err", "Mismatch"],
};
export function Status({ s }: { s: string }) {
  const [tone, label] = TONE[s] ?? ["", s.replace(/_/g, " ")];
  return <span className={`status ${tone}`}>{label}</span>;
}

export type Sort<K extends string> = { key: K; dir: "ascending" | "descending" };
export function SortTh<K extends string>({ k, label, sort, onSort, num, className }: { k: K; label: string; sort: Sort<K>; onSort: (s: Sort<K>) => void; num?: boolean; className?: string }) {
  const active = sort.key === k;
  return (
    <th className={[num ? "num" : "", className ?? ""].join(" ").trim() || undefined} aria-sort={active ? sort.dir : undefined}>
      <button type="button" onClick={() => onSort({ key: k, dir: active && sort.dir === "descending" ? "ascending" : "descending" })}>
        {label}<IconSort size={13} dir={active ? sort.dir : undefined} />
      </button>
    </th>
  );
}

export function SkeletonRows({ cols, rows = 6 }: { cols: number; rows?: number }) {
  return <>{Array.from({ length: rows }, (_, r) => (
    <tr key={r} aria-hidden>{Array.from({ length: cols }, (_, c) => (
      <td key={c}><span className="sk" style={{ width: c === 0 ? "70%" : "48%" }} /></td>))}</tr>))}</>;
}

export const humanCode = (c: string) => c.charAt(0) + c.slice(1).toLowerCase().replace(/_/g, " ");
export const fmtDuration = (ms: number | null | undefined) =>
  ms === null || ms === undefined ? "—" : ms < 1000 ? `${Math.round(ms)} ms` : ms < 120000 ? `${(ms / 1000).toFixed(1)} s` : `${(ms / 60000).toFixed(1)} min`;
