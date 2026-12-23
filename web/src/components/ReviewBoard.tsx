import { type ReactNode, useState } from 'react'
import type { CheckedChat } from '../types'
import { usePlayback } from '../usePlayback'
import { Chat } from './Chat'
import { Checklist } from './Checklist'
import { DraftPanel } from './DraftPanel'
import { SystemLog, logLineId } from './SystemLog'

interface Props {
  chat: CheckedChat
  /** False shows what happens today: the message goes out without a check. */
  checked: boolean
  startAtDraft?: boolean
  /** Shown under a decided message, for example the button that lets the agent fix it. */
  children?: ReactNode
}

/** Chat, waiting message and checklist. Give it a new `key` to start again. */
export function ReviewBoard({ chat, checked, startAtDraft = false, children }: Props) {
  const { shown, stage, skip, replay } = usePlayback(chat.messages.length, startAtDraft)
  const [marked, setMarked] = useState<number | null>(null)
  const decided = stage === 'decided'
  const isSent = decided && (!checked || chat.decision === 'SEND')

  function showLog(index: number) {
    setMarked(index)
    const line = document.getElementById(logLineId(index))
    line?.scrollIntoView({ block: 'center' })
    line?.focus({ preventScroll: true })
  }

  return (
    <>
      <div className="grid gap-x-6 gap-y-8 lg:grid-cols-[1fr_1fr_1.1fr]">
        <section aria-labelledby="chat-title" className="min-w-0">
          <div className="mb-2 flex items-center justify-between gap-3">
            <h2 id="chat-title" className="font-semibold">
              Chat
            </h2>
            <button
              type="button"
              onClick={decided ? replay : skip}
              className="py-1 text-sm leading-6 text-accent underline underline-offset-2 hover:text-ink"
            >
              {decided ? 'Play again' : 'Skip to the result'}
            </button>
          </div>
          <Chat
            messages={chat.messages}
            shown={shown}
            sent={isSent ? chat.draft : null}
            held={decided && !isSent}
          />
        </section>

        <section aria-labelledby="draft-title" className="min-w-0">
          <h2 id="draft-title" className="mb-2 py-1 leading-6 font-semibold">
            Message to the customer
          </h2>
          <DraftPanel chat={chat} stage={stage} checked={checked} onLog={showLog}>
            {children}
          </DraftPanel>
        </section>

        <section aria-labelledby="list-title" className="min-w-0">
          <h2 id="list-title" className="mb-2 py-1 leading-6 font-semibold">
            {checked ? 'What really happened' : 'What nobody checked'}
          </h2>
          {!decided ? (
            <p className="rounded-md border border-dashed border-line p-4 text-sm text-muted">
              {checked ? 'The list appears after the check.' : 'There is no check.'}
            </p>
          ) : checked ? (
            <Checklist chat={chat} onLog={showLog} />
          ) : (
            <Unchecked chat={chat} />
          )}
        </section>
      </div>
      {decided && <SystemLog lines={chat.log} marked={marked} />}
    </>
  )
}

function Unchecked({ chat }: { chat: CheckedChat }) {
  return (
    <div className="rounded-md border border-line bg-surface p-4 text-sm leading-relaxed">
      {chat.decision === 'SEND' ? (
        <p>
          This message is true. But without a check, nobody can tell it apart from a false one, and
          the customer gets no proof.
        </p>
      ) : (
        <>
          <p className="mb-2">
            The customer now believes the message. Nothing crashed, so nobody at the company notices.
            ReallyDone would have found:
          </p>
          <p className="font-medium break-words">{chat.summary}</p>
        </>
      )}
    </div>
  )
}
