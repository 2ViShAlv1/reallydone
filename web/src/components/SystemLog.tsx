import type { LogLine } from '../types'

export const logLineId = (index: number) => `log-line-${index}`

export function SystemLog({ lines, marked }: { lines: LogLine[]; marked: number | null }) {
  return (
    <section aria-labelledby="log-title" className="mt-10">
      <h2 id="log-title" className="text-lg font-semibold">
        System log
      </h2>
      <p className="mb-3 max-w-2xl text-sm text-muted">
        What the company’s system recorded. ReallyDone reads this, not the agent’s words.
      </p>
      <ol className="divide-y divide-line rounded-md border border-line bg-surface">
        {lines.map((line) => (
          <li
            key={line.index}
            id={logLineId(line.index)}
            tabIndex={-1}
            className={`grid gap-x-4 gap-y-1 p-3 text-xs sm:grid-cols-[3rem_1fr] lg:grid-cols-[3rem_1fr_1fr] ${
              marked === line.index ? 'bg-accent-soft' : ''
            }`}
          >
            <span className="font-mono font-semibold">{line.index}</span>
            <div className="min-w-0 font-mono">
              <p className={line.reads_only ? 'text-muted' : 'font-semibold'}>{line.tool}</p>
              <p className="break-all text-muted">{line.arguments}</p>
            </div>
            <div className="min-w-0 sm:col-start-2 lg:col-start-3">
              {!line.ok ? (
                <p className="font-mono break-words">Failed. {line.result}</p>
              ) : line.reads_only ? (
                <p className="text-muted">Read only. Nothing changed.</p>
              ) : line.changes.length === 0 ? (
                <p>Nothing changed.</p>
              ) : (
                <ul className="space-y-0.5 font-mono">
                  {line.changes.map((change) => (
                    <li key={change} className="break-words">
                      {change}
                    </li>
                  ))}
                </ul>
              )}
            </div>
          </li>
        ))}
      </ol>
    </section>
  )
}
