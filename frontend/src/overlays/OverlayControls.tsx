import type { ApiError } from "../data/dryadApi";

const YEARS: { value: number; label: string }[] = [
  { value: 0, label: "All years" },
  { value: 1950, label: "1950" },
  { value: 1980, label: "1980" },
  { value: 2000, label: "2000" },
  { value: 2015, label: "2015" },
];

interface Props {
  showPerimeters: boolean;
  onPerimeters: (v: boolean) => void;
  fromYear: number;
  onFromYear: (y: number) => void;
  perimLoading: boolean;
  perimError: ApiError | null;
  perimCount: number | null;
  showFires: boolean;
  onFires: (v: boolean) => void;
  fireLoading: boolean;
  fireError: ApiError | null;
  fireCount: number | null;
}

export default function OverlayControls(p: Props) {
  return (
    <div className="stack" style={{ marginTop: 14 }}>
      <div className="label">Fire overlays</div>

      <label className="check">
        <input type="checkbox" checked={p.showPerimeters} onChange={(e) => p.onPerimeters(e.target.checked)} />
        Historical fire perimeters
      </label>
      {p.showPerimeters && (
        <>
          <label className="check">Since
            <select value={p.fromYear} onChange={(e) => p.onFromYear(Number(e.target.value))}>
              {YEARS.map((y) => <option key={y.value} value={y.value}>{y.label}</option>)}
            </select>
          </label>
          {p.perimLoading && <div className="note">Loading perimeters…</div>}
          {p.perimError && <div className="note">{p.perimError.detail}</div>}
          {!p.perimLoading && !p.perimError && p.perimCount != null && (
            <div className="note">
              {p.perimCount} perimeters loaded (CAL FIRE final burn areas). Some old records carry placeholder years.
            </div>
          )}
        </>
      )}

      <label className="check">
        <input type="checkbox" checked={p.showFires} onChange={(e) => p.onFires(e.target.checked)} />
        Satellite fire detections
      </label>
      {p.showFires && (
        <>
          {p.fireLoading && <div className="note">Loading detections…</div>}
          {p.fireError && <div className="note">{p.fireError.detail}</div>}
          {!p.fireLoading && !p.fireError && p.fireCount === 0 && (
            <div className="note">No detections in this period. That is a valid quiet period, not an error.</div>
          )}
          {!p.fireLoading && !p.fireError && p.fireCount != null && p.fireCount > 0 && (
            <div className="note">{p.fireCount} thermal detections. These are satellite signals, not confirmed fires.</div>
          )}
        </>
      )}

      <div className="legend">
        <div className="lg"><span className="swatch" style={{ background: "#e8a33d" }} />Historical perimeter</div>
        <div className="lg"><span className="swatch" style={{ background: "#ff3b30" }} />Satellite detection</div>
      </div>
    </div>
  );
}
