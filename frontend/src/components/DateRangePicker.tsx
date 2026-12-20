import { useEffect, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";

import { MAX_RANGE_DAYS, PRESETS, daysBetween, describeRange, toYmd, type DateRange } from "../lib/dateRange";
import { Button, cx } from "./ui";

/** Preset list + custom range, written to the URL so all charts re-render on the same slice. */
export function DateRangePicker({ range }: { range: DateRange }) {
  const [params, setParams] = useSearchParams();
  const [open, setOpen] = useState(false);
  const [from, setFrom] = useState(range.from);
  const [to, setTo] = useState(range.to);
  const ref = useRef<HTMLDivElement>(null);
  const today = toYmd(new Date());

  useEffect(() => {
    setFrom(range.from);
    setTo(range.to);
  }, [range.from, range.to]);

  useEffect(() => {
    if (!open) return;
    const onDown = (e: MouseEvent) => {
      if (ref.current && !ref.current.contains(e.target as Node)) setOpen(false);
    };
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && setOpen(false);
    document.addEventListener("mousedown", onDown);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("mousedown", onDown);
      document.removeEventListener("keydown", onKey);
    };
  }, [open]);

  function choosePreset(id: string) {
    const next = new URLSearchParams(params);
    next.set("range", id);
    next.delete("from");
    next.delete("to");
    setParams(next);
    setOpen(false);
  }

  const customValid = Boolean(from && to && from <= to && daysBetween(from, to) <= MAX_RANGE_DAYS);

  function applyCustom() {
    if (!customValid) return;
    const next = new URLSearchParams(params);
    next.set("range", "custom");
    next.set("from", from);
    next.set("to", to);
    setParams(next);
    setOpen(false);
  }

  return (
    <div className="relative" ref={ref}>
      <Button variant="secondary" onClick={() => setOpen((o) => !o)} aria-expanded={open} aria-haspopup="dialog">
        <svg viewBox="0 0 20 20" className="h-4 w-4 text-ink-2" aria-hidden="true">
          <path
            fill="currentColor"
            d="M6 2a1 1 0 0 1 1 1v1h6V3a1 1 0 1 1 2 0v1h1a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2h1V3a1 1 0 0 1 1-1Zm10 7H4v7h12V9Z"
          />
        </svg>
        {describeRange(range)}
      </Button>
      {open && (
        <div
          role="dialog"
          aria-label="Choose date range"
          className="absolute right-0 z-30 mt-2 w-72 rounded-xl border border-line bg-surface p-1 shadow-lg sm:left-0 sm:right-auto"
        >
          <ul>
            {PRESETS.map((p) => (
              <li key={p.id}>
                <button
                  onClick={() => choosePreset(p.id)}
                  className={cx(
                    "flex w-full items-center justify-between rounded-lg px-3 py-2 text-left text-sm hover:bg-surface-2",
                    range.preset === p.id ? "font-semibold text-ink" : "text-ink-2",
                  )}
                >
                  {p.label}
                  {range.preset === p.id && <span aria-hidden="true">✓</span>}
                </button>
              </li>
            ))}
          </ul>
          <div className="mt-1 space-y-2 border-t border-line p-3">
            <p className="text-xs font-medium text-ink-2">Custom range</p>
            <div className="flex items-center gap-2">
              <input
                type="date"
                aria-label="From"
                value={from}
                max={to || today}
                onChange={(e) => setFrom(e.target.value)}
                className="w-full rounded-md border border-line bg-surface px-2 py-1 text-sm text-ink"
              />
              <span className="text-ink-2">–</span>
              <input
                type="date"
                aria-label="To"
                value={to}
                min={from}
                max={today}
                onChange={(e) => setTo(e.target.value)}
                className="w-full rounded-md border border-line bg-surface px-2 py-1 text-sm text-ink"
              />
            </div>
            {!customValid && from && to && (
              <p className="text-xs text-bad">Choose a range of up to {MAX_RANGE_DAYS} days.</p>
            )}
            <Button className="w-full" onClick={applyCustom} disabled={!customValid}>
              Apply
            </Button>
          </div>
        </div>
      )}
    </div>
  );
}
