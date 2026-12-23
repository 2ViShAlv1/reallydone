import type { ReactNode } from 'react'
import type { CheckedChat } from '../types'
import type { Stage } from '../usePlayback'
import { Receipt } from './Receipt'
import { RichText } from './RichText'

interface Props {
  chat: CheckedChat
  stage: Stage
  checked: boolean
  onLog: (index: number) => void
  children?: ReactNode
}

export function DraftPanel({ chat, stage, checked, onLog, children }: Props) {
  const decided = stage === 'decided'
  const held = decided && checked && chat.decision !== 'SEND'
  const sent = decided && !held
  const frame = held ? 'border-held' : sent ? 'border-sent' : 'border-line'

  return (
    <div>
      <div className={`rounded-md border-2 bg-surface ${frame}`}>
        <State stage={stage} checked={checked} decision={chat.decision} />
        {stage === 'chat' ? (
          <p className="p-4 text-sm text-muted">The agent is still talking to the customer.</p>
        ) : (
          <blockquote className="p-4 text-[0.95rem] leading-relaxed break-words whitespace-pre-wrap">
            <RichText text={chat.draft} />
          </blockquote>
        )}
      </div>

      {sent && checked && chat.receipt && <Receipt data={chat.receipt} onLog={onLog} />}

      {held && (
        <div className="mt-4 space-y-3 text-sm leading-relaxed">
          <div>
            <h3 className="font-semibold">Why it was held</h3>
            <p className="break-words">{chat.summary}</p>
          </div>
          {chat.fix_for_agent && (
            <div>
              <h3 className="font-semibold">What the agent is told</h3>
              <p className="break-words">{chat.fix_for_agent}</p>
            </div>
          )}
        </div>
      )}
      {decided && checked && chat.notes.length > 0 && (
        <div className="mt-3 text-sm leading-relaxed text-muted">
          <h3 className="font-semibold">Good to know</h3>
          {chat.notes.map((note) => (
            <p key={note} className="break-words">
              {note}
            </p>
          ))}
        </div>
      )}
      {decided && children}
    </div>
  )
}

function State({
  stage,
  checked,
  decision,
}: {
  stage: Stage
  checked: boolean
  decision: CheckedChat['decision']
}) {
  let word = 'WAITING'
  let detail = 'No message yet'
  let colour = 'bg-page text-muted'
  if (stage === 'checking') {
    word = checked ? 'CHECKING' : 'SENDING'
    detail = checked ? 'Comparing the message with the records' : 'Nobody checks it'
    colour = 'bg-accent-soft text-accent'
  } else if (stage === 'decided' && checked && decision !== 'SEND') {
    word = 'HELD'
    detail = decision === 'ESCALATE' ? 'A person has to look at it' : 'It goes back to the agent'
    colour = 'bg-held-soft text-held'
  } else if (stage === 'decided') {
    word = 'SENT'
    detail = checked ? 'With a receipt' : 'Without any check'
    colour = 'bg-sent-soft text-sent'
  }
  return (
    <div role="status" className={`rounded-t-[4px] px-4 py-3 ${colour}`}>
      <p className="text-4xl leading-none font-bold tracking-tight">{word}</p>
      <p className="mt-1 text-sm font-medium">{detail}</p>
    </div>
  )
}
