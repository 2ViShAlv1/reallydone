import type { CheckItem, CheckedChat, Status } from '../types'
import { LogLink } from './LogLink'

const WORDS: Record<Status, string> = {
  DONE: 'Done',
  WRONG_DETAILS: 'Wrong details',
  MISSING: 'Missing',
  DECLINED: 'Refused',
  UNSURE: 'Not certain',
  UNREQUESTED: 'Nobody asked',
  FALSE_CLAIM: 'Not true',
}
const IS_FINE: Status[] = ['DONE', 'DECLINED']

interface Props {
  chat: CheckedChat
  onLog: (index: number) => void
}

export function Checklist({ chat, onLog }: Props) {
  const groups = [
    { title: 'The customer asked', items: chat.items.filter((i) => i.request) },
    { title: 'The message says it is done', items: chat.items.filter((i) => i.claim) },
    { title: 'Changed, but not asked for', items: chat.items.filter((i) => !i.request && !i.claim) },
  ]
  return (
    <div className="space-y-5">
      {groups
        .filter((group) => group.items.length > 0)
        .map((group) => (
          <section key={group.title}>
            <h3 className="mb-2 text-sm font-semibold">{group.title}</h3>
            <ul className="divide-y divide-line rounded-md border border-line bg-surface">
              {group.items.map((item, i) => (
                <Row key={i} item={item} onLog={onLog} />
              ))}
            </ul>
          </section>
        ))}
    </div>
  )
}

function Row({ item, onLog }: { item: CheckItem; onLog: Props['onLog'] }) {
  const fine = IS_FINE.includes(item.status)
  return (
    <li className="p-3 text-sm leading-relaxed">
      <div className="flex items-start justify-between gap-3">
        <p className="min-w-0 break-words first-letter:uppercase">
          {item.request ?? item.claim ?? 'A change in the system'}
        </p>
        <span
          className={`shrink-0 rounded-sm px-1.5 py-0.5 text-xs font-semibold ${
            fine ? 'border border-line text-ink' : 'bg-ink text-white'
          }`}
        >
          {WORDS[item.status]}
        </span>
      </div>
      {!fine && <p className="mt-1 break-words text-muted">{item.reason}</p>}
      <div className="mt-1.5 flex items-start justify-between gap-3 font-mono text-xs">
        {item.changes.length > 0 ? (
          <ul className="min-w-0 space-y-0.5">
            {item.changes.map((change) => (
              <li key={change} className="break-words">
                {change}
              </li>
            ))}
          </ul>
        ) : (
          <span className="text-muted">no change in the log</span>
        )}
        {item.evidence_event !== null && <LogLink index={item.evidence_event} onLog={onLog} />}
      </div>
    </li>
  )
}
