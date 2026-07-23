import { useMemo, useRef, useState } from "react";

export interface TrendPoint {
  x: string;
  y: number; // fraction 0..1
}

/**
 * A single-series trend line (reject rate across runs) with an optional
 * "tripwire" threshold band — a shaded critical-colored region plus a dashed
 * reference line, mirroring OPERATIONS.md's alert-threshold framing. Single
 * series needs no legend box (dataviz skill) — the chart title names it.
 */
export function TrendChart({
  title,
  data,
  tripwireThreshold,
}: {
  title: string;
  data: TrendPoint[];
  tripwireThreshold?: number;
}) {
  const containerRef = useRef<HTMLDivElement>(null);
  const [hoverIndex, setHoverIndex] = useState<number | null>(null);

  const width = 640;
  const height = 220;
  const padding = { top: 16, right: 16, bottom: 28, left: 44 };
  const plotWidth = width - padding.left - padding.right;
  const plotHeight = height - padding.top - padding.bottom;

  const domainMax = useMemo(() => {
    const dataMax = data.reduce((m, p) => Math.max(m, p.y), 0);
    const withThreshold = Math.max(dataMax, tripwireThreshold ?? 0);
    return Math.max(withThreshold * 1.25, 0.05);
  }, [data, tripwireThreshold]);

  const xAt = (i: number) =>
    data.length <= 1 ? padding.left + plotWidth / 2 : padding.left + (i / (data.length - 1)) * plotWidth;
  const yAt = (v: number) => padding.top + plotHeight - (v / domainMax) * plotHeight;

  const linePath = data.map((p, i) => `${i === 0 ? "M" : "L"}${xAt(i)},${yAt(p.y)}`).join(" ");
  const areaPath =
    data.length > 0
      ? `${linePath} L${xAt(data.length - 1)},${padding.top + plotHeight} L${xAt(0)},${padding.top + plotHeight} Z`
      : "";

  const gridTicks = [0, 0.25, 0.5, 0.75, 1].map((t) => domainMax * t);

  function handleMouseMove(e: React.MouseEvent<HTMLDivElement>) {
    const rect = containerRef.current?.getBoundingClientRect();
    if (!rect || data.length === 0) return;
    const fraction = (e.clientX - rect.left) / rect.width;
    const index = Math.max(0, Math.min(data.length - 1, Math.round(fraction * (data.length - 1))));
    setHoverIndex(index);
  }

  const hovered = hoverIndex !== null ? data[hoverIndex] : null;

  return (
    <div>
      <div style={{ fontSize: 13, color: "var(--text-secondary)", marginBottom: 6 }}>{title}</div>
      <div
        ref={containerRef}
        style={{ position: "relative" }}
        onMouseMove={handleMouseMove}
        onMouseLeave={() => setHoverIndex(null)}
      >
        <svg viewBox={`0 0 ${width} ${height}`} width="100%" height={height} role="img" aria-label={title}>
          {gridTicks.map((t) => (
            <g key={t}>
              <line
                x1={padding.left}
                x2={width - padding.right}
                y1={yAt(t)}
                y2={yAt(t)}
                stroke="var(--gridline)"
                strokeWidth={1}
              />
              <text x={padding.left - 8} y={yAt(t)} textAnchor="end" dominantBaseline="middle" fontSize={10} fill="var(--text-muted)">
                {Math.round(t * 100)}%
              </text>
            </g>
          ))}

          {tripwireThreshold !== undefined && (
            <>
              <rect
                x={padding.left}
                y={padding.top}
                width={plotWidth}
                height={Math.max(0, yAt(tripwireThreshold) - padding.top)}
                fill="var(--status-critical)"
                opacity={0.08}
              />
              <line
                x1={padding.left}
                x2={width - padding.right}
                y1={yAt(tripwireThreshold)}
                y2={yAt(tripwireThreshold)}
                stroke="var(--status-critical)"
                strokeWidth={1}
                strokeDasharray="4 3"
              />
              <text
                x={width - padding.right}
                y={yAt(tripwireThreshold) - 4}
                textAnchor="end"
                fontSize={10}
                fill="var(--text-muted)"
              >
                ● tripwire {Math.round(tripwireThreshold * 100)}%
              </text>
            </>
          )}

          {data.length > 0 && <path d={areaPath} fill="var(--series-1)" opacity={0.1} stroke="none" />}
          {data.length > 0 && (
            <path d={linePath} fill="none" stroke="var(--series-1)" strokeWidth={2} strokeLinejoin="round" strokeLinecap="round" />
          )}

          {data.length > 0 && (
            <circle
              cx={xAt(data.length - 1)}
              cy={yAt(data[data.length - 1].y)}
              r={5}
              fill="var(--series-1)"
              stroke="var(--surface-1)"
              strokeWidth={2}
            />
          )}

          {hoverIndex !== null && (
            <line
              x1={xAt(hoverIndex)}
              x2={xAt(hoverIndex)}
              y1={padding.top}
              y2={padding.top + plotHeight}
              stroke="var(--baseline)"
              strokeWidth={1}
            />
          )}

          <line
            x1={padding.left}
            x2={width - padding.right}
            y1={padding.top + plotHeight}
            y2={padding.top + plotHeight}
            stroke="var(--baseline)"
            strokeWidth={1}
          />
        </svg>

        {hovered && (
          <div
            style={{
              position: "absolute",
              left: `${(xAt(hoverIndex!) / width) * 100}%`,
              top: 4,
              transform: "translateX(-50%)",
              background: "var(--surface-1)",
              border: "1px solid var(--border)",
              borderRadius: 6,
              padding: "4px 8px",
              fontSize: 12,
              color: "var(--text-primary)",
              pointerEvents: "none",
              whiteSpace: "nowrap",
              boxShadow: "0 2px 8px rgba(0,0,0,0.12)",
            }}
          >
            <div style={{ color: "var(--text-muted)", fontSize: 11 }}>{hovered.x}</div>
            <div style={{ fontWeight: 600 }}>{(hovered.y * 100).toFixed(1)}%</div>
          </div>
        )}
      </div>

      {data.length === 0 && (
        <div style={{ fontSize: 12, color: "var(--text-muted)", padding: "24px 0", textAlign: "center" }}>
          No runs yet
        </div>
      )}
    </div>
  );
}
