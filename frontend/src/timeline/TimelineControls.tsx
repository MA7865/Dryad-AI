import type { Frame } from "../data/types";

export interface CompareState {
  on: boolean;
  a: number;
  b: number;
}

interface Props {
  frames: Frame[];
  index: number;
  onIndex: (i: number) => void;
  playing: boolean;
  onPlaying: (v: boolean) => void;
  speedMs: number;
  onSpeed: (ms: number) => void;
  compare: CompareState;
  onCompare: (c: CompareState) => void;
  notes: string[];
  windowText: string;
  live: boolean;
}

const SPEEDS = [2000, 1200, 600];
const SPEED_LABEL: Record<number, string> = { 2000: "0.5x", 1200: "1x", 600: "2x" };

export default function TimelineControls(p: Props) {
  const n = p.frames.length;
  const f = p.frames[p.index];
  const step = (d: number) => p.onIndex((p.index + d + n) % n);
  const nextSpeed = () => p.onSpeed(SPEEDS[(SPEEDS.indexOf(p.speedMs) + 1) % SPEEDS.length]);

  if (p.live) {
    return (
      <div className="tl">
        <span className="frame">LIVE</span>
        <span className="muted mono">{p.windowText}</span>
      </div>
    );
  }

  return (
    <div>
      <div className="tl">
        <button className="btn" onClick={() => step(-1)} disabled={p.compare.on} aria-label="Previous frame">‹</button>
        <button className="btn primary" onClick={() => p.onPlaying(!p.playing)} disabled={p.compare.on} aria-label={p.playing ? "Pause" : "Play"}>
          {p.playing ? "❚❚" : "▶"}
        </button>
        <button className="btn" onClick={() => step(1)} disabled={p.compare.on} aria-label="Next frame">›</button>
        <span className="frame" title={p.windowText}>{p.compare.on ? "Δ COMPARE" : f?.label.replace(/ \(.*\)/, "")}</span>
        {!p.compare.on && f && f.season !== "summer" && <span className="exp" title={p.notes.join(" ")}>EXP</span>}
        <span style={{ flex: 1 }} />
        <button className="btn" onClick={nextSpeed} title="Playback speed">{SPEED_LABEL[p.speedMs] ?? "1x"}</button>
        <button className={`btn ${p.compare.on ? "on" : ""}`} onClick={() => p.onCompare({ ...p.compare, on: !p.compare.on })} title="Compare two frames: green rose, red fell">Δ</button>
      </div>

      {p.compare.on ? (
        <div className="tl" style={{ marginTop: 8 }}>
          <select value={p.compare.a} onChange={(e) => p.onCompare({ ...p.compare, a: Number(e.target.value) })} aria-label="From frame">
            {p.frames.map((fr, i) => <option key={fr.id} value={i}>{fr.label.replace(/ \(.*\)/, "")}</option>)}
          </select>
          <span className="muted">to</span>
          <select value={p.compare.b} onChange={(e) => p.onCompare({ ...p.compare, b: Number(e.target.value) })} aria-label="To frame">
            {p.frames.map((fr, i) => <option key={fr.id} value={i}>{fr.label.replace(/ \(.*\)/, "")}</option>)}
          </select>
        </div>
      ) : (
        <>
          <div className="ticks">
            {p.frames.map((fr, i) => (
              <span key={fr.id} title={fr.label} onClick={() => p.onIndex(i)}
                className={`tick ${fr.season === "summer" ? "summer" : ""} ${i === p.index ? "on" : ""}`} />
            ))}
          </div>
          <input type="range" min={0} max={Math.max(0, n - 1)} value={p.index} onChange={(e) => p.onIndex(Number(e.target.value))} aria-label="Frame" />
        </>
      )}
    </div>
  );
}