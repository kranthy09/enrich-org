import type { Outcome } from "../api/client";
import { OUTCOME_META } from "../lib/outcome";

/** The one place an outcome becomes a color + icon + label. Status color is
 * never shown alone — the icon and label always ride along (dataviz skill's
 * "never color alone" rule for status palettes). */
export function OutcomeBadge({ outcome }: { outcome: Outcome }) {
  const meta = OUTCOME_META[outcome];
  return (
    <span
      style={{
        display: "inline-flex",
        alignItems: "center",
        gap: 6,
        padding: "2px 9px",
        borderRadius: 999,
        fontSize: 12,
        fontWeight: 600,
        color: meta.color,
        border: `1px solid ${meta.color}`,
        background: `color-mix(in srgb, ${meta.color} 12%, transparent)`,
        whiteSpace: "nowrap",
      }}
    >
      <span aria-hidden="true">{meta.icon}</span>
      {meta.label}
    </span>
  );
}
