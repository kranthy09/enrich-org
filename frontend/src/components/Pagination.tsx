const buttonStyle = {
  background: "var(--surface-1)",
  border: "1px solid var(--border)",
  borderRadius: 6,
  padding: "5px 10px",
  fontSize: 13,
  color: "var(--text-primary)",
};

export function Pagination({
  page,
  pageCount,
  total,
  pageSize,
  onChange,
}: {
  page: number;
  pageCount: number;
  total: number;
  pageSize: number;
  onChange: (page: number) => void;
}) {
  if (pageCount <= 1) return null;

  const start = (page - 1) * pageSize + 1;
  const end = Math.min(page * pageSize, total);

  return (
    <div style={{ display: "flex", alignItems: "center", gap: 12, marginTop: 12, fontSize: 13 }}>
      <button disabled={page <= 1} onClick={() => onChange(page - 1)} style={buttonStyle}>
        ‹ Prev
      </button>
      <span style={{ color: "var(--text-secondary)", fontVariantNumeric: "tabular-nums" }}>
        {start}–{end} of {total}
      </span>
      <button disabled={page >= pageCount} onClick={() => onChange(page + 1)} style={buttonStyle}>
        Next ›
      </button>
    </div>
  );
}
