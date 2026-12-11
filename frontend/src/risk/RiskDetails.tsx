import type { RiskProps } from "../data/types";

interface Props {
  patchId: string;
  props: RiskProps | null;
  loading: boolean;
  onClose: () => void;
}

const UNAVAILABLE = "Data unavailable";
const num = (v: number | null | undefined, digits = 1, unit = "") =>
  v == null ? UNAVAILABLE : `${v.toFixed(digits)}${unit}`;
const driverText = (d: unknown): string => (typeof d === "string" ? d : JSON.stringify(d));

function Row({ k, v }: { k: string; v: string }) {
  return (
    <div style={{ display: "flex", justifyContent: "space-between", gap: 12 }}>
      <span className="muted">{k}</span>
      <span>{v}</span>
    </div>
  );
}

export default function RiskDetails(p: Props) {
  const r = p.props;
  return (
    <div className="stack">
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
        <div className="label">Ignition risk · <span className="mono small">{p.patchId}</span></div>
        <button className="ghost" onClick={p.onClose} title="Close">×</button>
      </div>

      {!r ? (
        <div className="note">{p.loading ? "Loading…" : UNAVAILABLE}</div>
      ) : (
        <>
          <Row k="Band" v={r.risk_band.replace(/_/g, " ")} />
          <Row k="Index" v={num(r.risk_score, 3)} />
          <Row k="Rank among patches" v={num(r.risk_percentile, 0)} />
          {r.risk_change != null && <Row k="Change vs baseline" v={num(r.risk_change, 3)} />}
          <Row k="Vapour pressure deficit" v={num(r.vpd_kpa, 2, " kPa")} />
          <Row k="Wind speed" v={num(r.wind_speed_ms, 1, " m/s")} />

          <div className="label">Main drivers</div>
          {r.top_drivers.length > 0
            ? r.top_drivers.map((d, i) => <div key={i} className="note">{driverText(d)}</div>)
            : <div className="note">{UNAVAILABLE}</div>}

          {r.warnings.length > 0 && (
            <div className="note">Not fully scored: {r.warnings.join(", ").replace(/_/g, " ")}.</div>
          )}

          <div className="note">{r.model_note}</div>
          <div className="note mono small">
            {r.model_version} · {r.data_kind} · {r.source} · valid {r.valid_at}
          </div>
        </>
      )}
    </div>
  );
}
