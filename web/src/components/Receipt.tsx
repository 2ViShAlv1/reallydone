import type { ReceiptData } from '../types'
import { LogLink } from './LogLink'

export function Receipt({ data, onLog }: { data: ReceiptData; onLog: (index: number) => void }) {
  return (
    <div className="receipt-slot border-t-4 border-ink">
      <section
        aria-label="Receipt"
        className="receipt-paper bg-surface px-4 pt-4 font-mono text-xs leading-relaxed"
      >
        <h3 className="text-center text-sm font-semibold">Receipt</h3>
        <p className="mb-3 text-center text-muted">checked against the system log</p>
        <ol className="space-y-3 border-y border-dashed border-ink/40 py-3">
          {data.lines.map((line, i) => (
            <li key={i}>
              <p className="font-medium break-words">{line.text}</p>
              <ul className="mt-1 space-y-0.5">
                {line.changes.map((change, j) => (
                  <li key={j} className="flex justify-between gap-3">
                    <span className="min-w-0 break-words">{change.text}</span>
                    <LogLink index={change.index} onLog={onLog} short />
                  </li>
                ))}
              </ul>
              {line.not_compared.length > 0 && (
                <p className="mt-1 text-muted">Not compared: {line.not_compared.join('; ')}</p>
              )}
            </li>
          ))}
        </ol>
        <p className="mt-3 break-words text-muted">
          Chat {data.conversation_id}
          <br />
          Belongs only to message {data.message_sha256.slice(0, 16)}
        </p>
      </section>
    </div>
  )
}
