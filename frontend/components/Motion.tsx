"use client";
/* Motion primitives. Every effect here explains state (a number changing, a document moving through the
 * pipeline, a field that needs attention). All of it is skipped under prefers-reduced-motion. */
import { useEffect, useRef, useState } from "react";

const reduced = () => typeof window !== "undefined" && window.matchMedia("(prefers-reduced-motion: reduce)").matches;

/** Counts from the previously shown value to the new one (first paint counts up from 0). */
export function CountUp({ value, decimals = 0, ms = 700 }: { value: number; decimals?: number; ms?: number }) {
  const [shown, setShown] = useState(0);
  const from = useRef(0);
  useEffect(() => {
    if (reduced()) { setShown(value); return; }
    const start = performance.now(), a = from.current, b = value;
    let raf = 0;
    const tick = (t: number) => {
      const k = Math.min(1, (t - start) / ms), e = 1 - Math.pow(1 - k, 3);
      const v = a + (b - a) * e;
      setShown(v); from.current = v;
      if (k < 1) raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, [value, ms]);
  return <>{shown.toLocaleString(undefined, { minimumFractionDigits: decimals, maximumFractionDigits: decimals })}</>;
}

/* The pipeline a document goes through, in the order the worker runs it. */
const STEPS = ["Read", "Split", "Extract", "Check", "Index"] as const;
function stepOf(stage: string | null | undefined): number {
  const s = (stage ?? "").toLowerCase();
  if (s.startsWith("text extraction") || s.startsWith("reading pages") || s.startsWith("spreadsheet")) return 0;
  if (s.startsWith("segmentation")) return 1;
  if (s.startsWith("ai extraction") || s.startsWith("extracting invoices")) return 2;
  if (s.startsWith("validation")) return 3;
  if (s.startsWith("embeddings")) return 4;
  if (s === "done") return 5;
  return -1; // queued
}

/** Five-step tracker for a live document: finished steps are filled, the current one pulses. */
export function PipelineSteps({ stage, label }: { stage: string | null | undefined; label: string }) {
  const at = stepOf(stage);
  return (
    <ol className="steps" aria-label={`Pipeline for ${label}: ${at < 0 ? "queued" : STEPS[Math.min(at, 4)]}`}>
      {STEPS.map((s, i) => (
        <li key={s} className={i < at ? "done" : i === at ? "now" : ""} aria-current={i === at ? "step" : undefined}>
          <i aria-hidden /><span>{s}</span>
        </li>
      ))}
    </ol>
  );
}

/** Empty-state illustration: three invoices in 3D that tilt toward the pointer while a scan line reads
 *  the front one and its wrong total gets flagged — the product in one picture. Decorative only. */
export function DocStack() {
  const el = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const node = el.current;
    if (!node || reduced()) return;
    let raf = 0;
    const move = (e: PointerEvent) => {
      const r = node.getBoundingClientRect();
      const x = Math.max(-1, Math.min(1, (e.clientX - (r.left + r.width / 2)) / (r.width * 1.5)));
      const y = Math.max(-1, Math.min(1, (e.clientY - (r.top + r.height / 2)) / (r.height * 1.5)));
      cancelAnimationFrame(raf);
      raf = requestAnimationFrame(() => {
        node.style.setProperty("--rx", `${(-y * 10).toFixed(2)}deg`);
        node.style.setProperty("--ry", `${(x * 14).toFixed(2)}deg`);
      });
    };
    window.addEventListener("pointermove", move, { passive: true });
    return () => { window.removeEventListener("pointermove", move); cancelAnimationFrame(raf); };
  }, []);
  return (
    <div className="stack3d" ref={el} aria-hidden>
      <div className="stack3d-rig">
        <div className="paper p3" /><div className="paper p2" />
        <div className="paper p1">
          <b className="ln w40 ink" /><b className="ln w25" />
          <div className="rows">{[70, 55, 62].map((w, i) => <div key={i}><b className="ln" style={{ width: `${w}%` }} /><b className="ln w15" /></div>)}</div>
          <div className="tot"><b className="ln w25" /><b className="ln w15 bad" /></div>
          <span className="flag">≠</span>
          <span className="beam" />
        </div>
      </div>
    </div>
  );
}
