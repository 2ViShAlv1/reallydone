import { useState } from 'react'
import { Choice } from '../components/Choice'
import { Comparison } from '../components/Comparison'
import { count, percent, results } from '../data'
import type { GroupName } from '../types'

const NAMES: Record<string, string> = {
  'gpt-4o-airline': 'GPT-4o, airline',
  'gpt-4o-retail': 'GPT-4o, shop',
  'sonnet-35-new-airline': 'Claude 3.5 Sonnet, airline',
  'sonnet-35-new-retail': 'Claude 3.5 Sonnet, shop',
}

const GROUPS: { value: GroupName; text: string }[] = [
  { value: 'all', text: 'All chats' },
  { value: 'airline', text: 'Airline' },
  { value: 'retail', text: 'Shop' },
]

export function Results() {
  const [group, setGroup] = useState<GroupName>('all')
  const test = results.eval
  const { reallydone: ours, llm_judge: judge, text_model_same_stops: text } = test.methods
  const groupRates = ours[group]
  return (
    <div className="max-w-4xl">
      <h1 className="text-3xl font-bold tracking-tight sm:text-[2.6rem] sm:leading-tight">
        It stopped {ours.all.right_stops} of {ours.all.wrong_jobs} wrong jobs. An AI judge stopped{' '}
        {judge.all.right_stops}.
      </h1>
      <p className="mt-4 max-w-3xl text-lg leading-relaxed">
        We tested ReallyDone once, on {test.chats} chats from {test.tasks} tasks it had never seen.
        In every chat the agent said “done”. {percent(ours.all.precision ?? 0)} of the messages it
        stopped were about a wrong job. {ours.all.wrong_jobs - ours.all.right_stops} wrong jobs still
        went through.
      </p>

      <section className="mt-8" aria-labelledby="compare-title">
        <h2 id="compare-title" className="mb-3 text-xl font-semibold">
          Compared with other ways to check
        </h2>
        <Choice label="Which chats" value={group} onChange={setGroup} options={GROUPS} />
        <p className="mt-2 mb-3 text-sm text-muted">
          {groupRates.chats} chats, {groupRates.wrong_jobs} wrong jobs. The small numbers are the
          range we expect on other tasks of the same kind (95%).
        </p>
        <Comparison data={test} group={group} />
      </section>

      <section className="mt-8 max-w-3xl space-y-3 leading-relaxed">
        <h2 className="text-xl font-semibold">What this means</h2>
        <p>
          <strong>This AI was a poor judge.</strong> The same model ({test.model}), asked to judge
          the work itself, stopped only {judge.all.right_stops} wrong jobs. It made no false stop. A
          bigger model could do better. We did not test one.
        </p>
        <p>
          <strong>A text model comes close in total, for a different reason.</strong> With the same
          number of stops it caught {text.all.right_stops}. But it stopped {text.airline.stops} of{' '}
          {text.airline.chats} airline messages, good or bad. In the shop it caught{' '}
          {text.retail.right_stops} of {text.retail.wrong_jobs}, and ReallyDone{' '}
          {ours.retail.right_stops}, with more false stops ({ours.retail.false_stops} against{' '}
          {text.retail.false_stops}). It also cannot say what is wrong. ReallyDone names the missing
          change.
        </p>
        <p>
          <strong>What it misses.</strong> Mostly jobs where the records fit the chat, but the chat
          itself went wrong. We read ten of its mistakes and{' '}
          <a
            href="https://github.com/2ViShAlv1/reallydone/blob/main/results/error_analysis.md"
            className="text-accent underline underline-offset-2"
          >
            wrote down what happened
          </a>
          .
        </p>
      </section>

      <Problem />
    </div>
  )
}

function Problem() {
  const { by_actions_match: all, by_agent_and_domain: groups, done_rule } = results.problem_size
  return (
    <section className="mt-14 border-t border-line pt-10">
      <h2 className="max-w-3xl text-2xl font-bold tracking-tight">
        The problem: in {percent(all.share_of_wrong_chats_that_said_done)} of the wrong jobs, the
        agent still said “done”
      </h2>
      <p className="mt-4 max-w-3xl leading-relaxed">
        We looked at {count(all.chats)} public test chats. In {count(all.wrong)} of them the agent
        did not make exactly the right changes. In {count(all.said_done_while_wrong)} of those it
        still told the customer that a change was done. Seen from the customer’s side: of{' '}
        {count(all.said_done)} chats with a “done” message,{' '}
        {percent(all.share_of_done_chats_that_were_wrong)} were wrong.
      </p>

      <div className="mt-6 rounded-md border border-line bg-surface">
        <table className="w-full text-sm">
          <thead>
            <tr className="border-b border-line text-left align-bottom">
              <th className="p-3 font-semibold">AI agent and company</th>
              <th className="hidden p-3 text-right font-semibold sm:table-cell">Chats</th>
              <th className="p-3 text-right font-semibold">Said “done”</th>
              <th className="hidden p-3 text-right font-semibold sm:table-cell">Of these wrong</th>
              <th className="p-3 text-right font-semibold">Of these wrong, share</th>
            </tr>
          </thead>
          <tbody className="tabular-nums">
            {Object.entries(groups).map(([key, group]) => (
              <tr key={key} className="border-b border-line last:border-0">
                <th scope="row" className="p-3 text-left font-normal">
                  {NAMES[key] ?? key}
                </th>
                <td className="hidden p-3 text-right sm:table-cell">{count(group.chats)}</td>
                <td className="p-3 text-right">{count(group.said_done)}</td>
                <td className="hidden p-3 text-right sm:table-cell">
                  {count(group.said_done_while_wrong)}
                </td>
                <td className="p-3 text-right font-semibold">
                  {percent(group.share_of_done_chats_that_were_wrong)}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <div className="mt-8 max-w-3xl space-y-3 leading-relaxed">
        <h3 className="text-lg font-semibold">How this was counted</h3>
        <p>
          A job counts as wrong when the agent’s changes are not exactly the changes that the test
          data lists as correct. {done_rule}
        </p>
      </div>
    </section>
  )
}
