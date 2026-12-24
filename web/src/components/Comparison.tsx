import { percent } from '../data'
import type { EvalData, GroupName, MethodName, Rates, RateName } from '../types'

const METHODS: { key: MethodName; name: string; about: string }[] = [
  { key: 'reallydone', name: 'ReallyDone', about: 'Compares the chat, the message and the records' },
  { key: 'llm_judge', name: 'Ask an AI', about: 'The same model reads chat and log, and decides' },
  { key: 'text_model', name: 'Text model', about: 'Learned from the wording of old chats' },
  {
    key: 'text_model_same_stops',
    name: 'Text model, fewer stops',
    about: 'Stops exactly as many messages as ReallyDone',
  },
  { key: 'tool_check', name: 'Simple rule', about: 'Stops only if the agent changed nothing' },
  { key: 'always_send', name: 'No check', about: 'Every message goes out' },
]

const COLUMNS: { key: RateName; name: string }[] = [
  { key: 'recall', name: 'Wrong jobs stopped' },
  { key: 'false_stop_share', name: 'Good messages stopped' },
  { key: 'precision', name: 'Stops that were right' },
]

export function Comparison({ data, group }: { data: EvalData; group: GroupName }) {
  return (
    <div className="overflow-x-auto rounded-md border border-line bg-surface">
      <table className="w-full text-sm">
        <thead>
          <tr className="border-b border-line text-left align-bottom">
            <th className="px-2 py-3 font-semibold sm:px-3">Method</th>
            {COLUMNS.map((column) => (
              <th key={column.key} className="px-2 py-3 text-right sm:px-3 font-semibold">
                {column.name}
              </th>
            ))}
          </tr>
        </thead>
        <tbody className="tabular-nums">
          {METHODS.map(({ key, name, about }) => (
            <tr
              key={key}
              className={`border-b border-line align-top last:border-0 ${
                key === 'reallydone' ? 'bg-accent-soft' : ''
              }`}
            >
              <th scope="row" className="px-2 py-3 text-left font-semibold sm:px-3">
                {name}
                <span className="hidden font-normal text-muted sm:block">{about}</span>
              </th>
              {COLUMNS.map((column) => (
                <Cell key={column.key} rates={data.methods[key][group]} rate={column.key} />
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

function Cell({ rates, rate }: { rates: Rates; rate: RateName }) {
  const value = rates[rate]
  const range = rates.range_95[rate]
  if (value === null) return <td className="px-2 py-3 text-right sm:px-3 text-muted">no stops</td>
  return (
    <td className="px-2 py-3 text-right sm:px-3">
      <span className="font-semibold">{percent(value)}</span>
      {range && range[0] !== range[1] && (
        <span className="block whitespace-nowrap text-muted">
          {Math.round(range[0] * 100)}–{percent(range[1])}
        </span>
      )}
    </td>
  )
}
