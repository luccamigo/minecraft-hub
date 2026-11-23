import { Activity, Cpu, HardDrive, Users } from "lucide-react";
import type { HistoryPoint } from "../api/types";

interface HistoryChartProps {
  history: HistoryPoint[];
  loading: boolean;
  error: string | null;
}

interface SparklineCardProps {
  title: string;
  unit: string;
  values: number[];
  maxY: number;
  stroke: string;
  fill: string;
  latestLabel: string;
  peakLabel: string;
  icon: React.ReactNode;
}

function buildPolyline(values: number[], maxY: number, width: number, height: number): string {
  if (values.length === 0) return "";
  const safeMax = maxY > 0 ? maxY : 1;
  if (values.length === 1) {
    const y = height - Math.min(1, Math.max(0, values[0] / safeMax)) * (height - 8) - 4;
    return `0,${y.toFixed(1)} ${width},${y.toFixed(1)}`;
  }
  return values
    .map((v, i) => {
      const x = (i / (values.length - 1)) * width;
      const ratio = Math.min(1, Math.max(0, v / safeMax));
      const y = height - ratio * (height - 8) - 4;
      return `${x.toFixed(1)},${y.toFixed(1)}`;
    })
    .join(" ");
}

function SparklineCard({
  title,
  values,
  maxY,
  stroke,
  fill,
  latestLabel,
  peakLabel,
  icon,
}: SparklineCardProps) {
  const width = 240;
  const height = 64;
  const line = buildPolyline(values, maxY, width, height);
  const area = line ? `0,${height} ${line} ${width},${height}` : "";

  return (
    <article className="rounded-xl border border-white/[0.06] bg-[#0c0f15] p-4">
      <div className="flex items-center justify-between gap-2 text-xs text-zinc-400">
        <span className="inline-flex items-center gap-1.5 font-medium uppercase tracking-wider">
          {icon}
          <span>{title}</span>
        </span>
        <span className="tabular-nums font-semibold text-zinc-100">
          {latestLabel}
        </span>
      </div>
      <div className="mt-3">
        <svg
          viewBox={`0 0 ${width} ${height}`}
          className="h-16 w-full overflow-visible"
          role="img"
          aria-label={`Série histórica de ${title}: último ${latestLabel}, pico ${peakLabel}`}
        >
          <line
            x1="0"
            y1={height - 4}
            x2={width}
            y2={height - 4}
            stroke="rgba(255,255,255,0.06)"
            strokeWidth="1"
          />
          {area && <polygon points={area} fill={fill} />}
          {line && (
            <polyline
              points={line}
              fill="none"
              stroke={stroke}
              strokeWidth="2"
              strokeLinejoin="round"
              strokeLinecap="round"
            />
          )}
        </svg>
      </div>
      <div className="mt-2 flex items-center justify-between text-[11px] text-zinc-500 tabular-nums">
        <span>{values.length} amostras</span>
        <span>Pico: {peakLabel}</span>
      </div>
    </article>
  );
}

export function HistoryChart({ history, loading, error }: HistoryChartProps) {
  const cpuValues = history
    .map((h) => h.cpu)
    .filter((v): v is number => v !== null);
  const ramValues = history
    .map((h) => h.memoryPercent)
    .filter((v): v is number => v !== null);
  const playerValues = history
    .map((h) => h.playersOnline)
    .filter((v): v is number => v !== null);

  const last = history[history.length - 1];
  const cpuPeak = cpuValues.length > 0 ? Math.max(...cpuValues) : null;
  const ramPeak = ramValues.length > 0 ? Math.max(...ramValues) : null;
  const playerPeak = playerValues.length > 0 ? Math.max(...playerValues) : null;
  const maxPlayers = Math.max(
    last?.playersMax ?? 0,
    playerPeak ?? 0,
    1,
  );

  return (
    <section
      aria-label="Histórico recente de métricas"
      className="rounded-2xl border border-white/[0.07] bg-[#10131a] p-5"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <Activity className="h-4 w-4 text-emerald-400" aria-hidden="true" />
          <h2 className="text-sm font-semibold text-zinc-100">
            Histórico recente
          </h2>
        </div>
        {history.length > 0 && (
          <span className="text-xs text-zinc-500 tabular-nums">
            {history.length} {history.length === 1 ? "ponto" : "pontos"}
          </span>
        )}
      </div>

      {loading && history.length === 0 ? (
        <div className="mt-4 grid grid-cols-1 gap-3 lg:grid-cols-3">
          {Array.from({ length: 3 }).map((_, idx) => (
            <div
              key={idx}
              className="h-32 animate-pulse rounded-xl border border-white/[0.05] bg-white/[0.02]"
            />
          ))}
        </div>
      ) : error && history.length === 0 ? (
        <p className="mt-3 text-xs text-zinc-400">
          Histórico indisponível no momento.
        </p>
      ) : history.length === 0 ? (
        <p className="mt-3 text-xs text-zinc-500">
          Sem pontos históricos disponíveis ainda.
        </p>
      ) : (
        <div className="mt-4 grid grid-cols-1 gap-3 lg:grid-cols-3">
          <SparklineCard
            title="CPU"
            unit="%"
            values={cpuValues}
            maxY={100}
            stroke="#10b981"
            fill="rgba(16,185,129,0.12)"
            latestLabel={
              last?.cpu !== null && last?.cpu !== undefined
                ? `${last.cpu.toFixed(1)}%`
                : "—"
            }
            peakLabel={cpuPeak !== null ? `${cpuPeak.toFixed(1)}%` : "—"}
            icon={<Cpu className="h-3.5 w-3.5 text-emerald-400" aria-hidden="true" />}
          />
          <SparklineCard
            title="Memória RAM"
            unit="%"
            values={ramValues}
            maxY={100}
            stroke="#38bdf8"
            fill="rgba(56,189,248,0.12)"
            latestLabel={
              last?.memoryPercent !== null && last?.memoryPercent !== undefined
                ? `${last.memoryPercent.toFixed(1)}%`
                : "—"
            }
            peakLabel={ramPeak !== null ? `${ramPeak.toFixed(1)}%` : "—"}
            icon={<HardDrive className="h-3.5 w-3.5 text-sky-400" aria-hidden="true" />}
          />
          <SparklineCard
            title="Jogadores"
            unit=""
            values={playerValues}
            maxY={maxPlayers}
            stroke="#fbbf24"
            fill="rgba(251,191,36,0.12)"
            latestLabel={
              last?.playersOnline !== null && last?.playersOnline !== undefined
                ? `${last.playersOnline}${last.playersMax ? ` / ${last.playersMax}` : ""}`
                : "—"
            }
            peakLabel={playerPeak !== null ? String(playerPeak) : "—"}
            icon={<Users className="h-3.5 w-3.5 text-amber-400" aria-hidden="true" />}
          />
        </div>
      )}
    </section>
  );
}
