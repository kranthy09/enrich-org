/** Meter / progress track (dataviz skill): the fill carries the value, the
 * unfilled track stays a neutral recessive gray so the fill is the only
 * thing doing the talking. */
export function ProgressBar({
  fraction,
  color = "var(--series-1)",
  label,
}: {
  fraction: number;
  color?: string;
  label?: string;
}) {
  const pct = Math.max(0, Math.min(1, fraction)) * 100;
  return (
    <div>
      {label && (
        <div style={{ fontSize: 12, color: "var(--text-secondary)", marginBottom: 4 }}>{label}</div>
      )}
      <div
        role="progressbar"
        aria-valuenow={Math.round(pct)}
        aria-valuemin={0}
        aria-valuemax={100}
        style={{
          height: 8,
          borderRadius: 4,
          background: "var(--gridline)",
          overflow: "hidden",
        }}
      >
        <div
          style={{
            height: "100%",
            width: `${pct}%`,
            background: color,
            borderRadius: 4,
            transition: "width 300ms ease",
          }}
        />
      </div>
    </div>
  );
}
