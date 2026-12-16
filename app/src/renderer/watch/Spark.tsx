// The small line beside a company's move note on the Watchlist: its move since the report at each
// close from it (the engine's since_path, 0 first), over a dotted line at no move. Green when it
// ends up, red when it ends down, grey when it ends where it began.

import { moveTone } from './watch'

const W = 96
const H = 26
const PAD = 3

export function Spark({ path }: { path: number[] }) {
  if (path.length < 2) return null
  const lo = Math.min(0, ...path)
  const hi = Math.max(0, ...path)
  const span = hi - lo || 1
  const x = (i: number) => PAD + (i / (path.length - 1)) * (W - 2 * PAD)
  const y = (v: number) => PAD + (1 - (v - lo) / span) * (H - 2 * PAD)
  const line = path.map((v, i) => `${i ? 'L' : 'M'}${x(i).toFixed(1)} ${y(v).toFixed(1)}`).join('')
  const last = path[path.length - 1]
  return (
    <svg className={`wspark ${moveTone(last)}`} viewBox={`0 0 ${W} ${H}`} width={W} height={H} aria-hidden="true">
      <line className="zero" x1={PAD} x2={W - PAD} y1={y(0)} y2={y(0)} />
      <path d={line} />
      <circle cx={x(path.length - 1)} cy={y(last)} r={2.2} />
    </svg>
  )
}
