import { useState } from 'react'
import { Choice } from '../components/Choice'
import { ReviewBoard } from '../components/ReviewBoard'
import { demo } from '../data'

type Mode = 'without' | 'with'

export function Demo() {
  const [chatId, setChatId] = useState(demo.chats[0].id)
  const [mode, setMode] = useState<Mode>('with')
  const chat = demo.chats.find((c) => c.id === chatId) ?? demo.chats[0]

  return (
    <>
      <p className="max-w-3xl text-lg leading-relaxed">
        AI agents say “Done!” even when they are not. ReallyDone checks the real records before the
        customer sees the message.
      </p>

      <h1 className="mt-6 max-w-4xl text-3xl leading-tight font-bold tracking-tight sm:text-[2.6rem]">
        {chat.headline}
      </h1>

      <div className="mt-6 mb-8 flex flex-wrap items-start justify-between gap-x-8 gap-y-4">
        <div>
          <Choice
            label="Example chat"
            value={chatId}
            onChange={setChatId}
            options={demo.chats.map((c) => ({ value: c.id, text: c.tab }))}
          />
          <p className="mt-2 text-sm text-muted">
            {demo.source} ({chat.id})
          </p>
        </div>
        <Choice
          strong
          label="Check messages or not"
          value={mode}
          onChange={setMode}
          options={[
            { value: 'without', text: 'Without ReallyDone' },
            { value: 'with', text: 'With ReallyDone' },
          ]}
        />
      </div>

      {/* A new chat plays from the start. Switching the check starts at the waiting message. */}
      <ReviewBoardFor key={chatId} chat={chat} mode={mode} />
    </>
  )
}

function ReviewBoardFor({ chat, mode }: { chat: (typeof demo.chats)[number]; mode: Mode }) {
  const [firstMode] = useState(mode)
  const [switched, setSwitched] = useState(false)
  if (mode !== firstMode && !switched) setSwitched(true)
  return (
    <ReviewBoard key={mode} chat={chat} checked={mode === 'with'} startAtDraft={switched} />
  )
}
