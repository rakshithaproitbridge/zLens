import type { ReactNode } from "react";

import { cx } from "./ui";

export interface BarListRow {
  key: string;
  label: ReactNode;
  value: number;
  display: string; // formatted main value
  extra?: string[]; // extra columns (e.g. %, avg time)
  title?: string;
}

/**
 * Ranked horizontal bars: label + value, with a light accent bar behind each row
 * proportional to the largest value. It reads like a table (so it is its own
 * accessible "table view") and compares magnitudes better than a pie or donut.
 */
export function BarList({
  rows,
  valueHeader,
  labelHeader,
  extraHeaders = [],
}: {
  rows: BarListRow[];
  labelHeader: string;
  valueHeader: string;
  extraHeaders?: string[];
}) {
  const max = Math.max(1, ...rows.map((r) => r.value));
  return (
    <table className="tabular w-full table-fixed text-sm">
      <thead>
        <tr className="text-left text-xs text-ink-2">
          <th className="pb-2 font-medium">{labelHeader}</th>
          {extraHeaders.map((h) => (
            <th key={h} className="hidden w-20 pb-2 text-right font-medium sm:table-cell">
              {h}
            </th>
          ))}
          <th className="w-20 pb-2 text-right font-medium">{valueHeader}</th>
        </tr>
      </thead>
      <tbody>
        {rows.map((row) => (
          <tr key={row.key} className="group">
            <td className="py-0.5 pr-2">
              <div className="relative h-8 overflow-hidden rounded-md" title={row.title}>
                <div
                  className="absolute inset-y-0 left-0 rounded-md bg-accent-tint transition-[width] group-hover:bg-accent/25"
                  style={{ width: `${Math.max(2, (row.value / max) * 100)}%` }}
                  aria-hidden="true"
                />
                <div className="relative flex h-full items-center gap-2 truncate px-2 text-ink">{row.label}</div>
              </div>
            </td>
            {(row.extra ?? []).map((value, i) => (
              <td key={i} className={cx("hidden py-0.5 text-right text-ink-2 sm:table-cell")}>
                {value}
              </td>
            ))}
            <td className="py-0.5 text-right font-medium text-ink">{row.display}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}
