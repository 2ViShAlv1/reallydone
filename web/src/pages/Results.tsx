import { count, percent, results } from '../data'

const NAMES: Record<string, string> = {
  'gpt-4o-airline': 'GPT-4o, airline',
  'gpt-4o-retail': 'GPT-4o, shop',
  'sonnet-35-new-airline': 'Claude 3.5 Sonnet, airline',
  'sonnet-35-new-retail': 'Claude 3.5 Sonnet, shop',
}

export function Results() {
  const { by_actions_match: all, by_agent_and_domain: groups, done_rule } = results.problem_size
  return (
    <div className="max-w-4xl">
      <h1 className="text-3xl font-bold tracking-tight sm:text-[2.6rem] sm:leading-tight">
        In {percent(all.share_of_wrong_chats_that_said_done)} of the wrong jobs, the agent still said
        “done”
      </h1>
      <p className="mt-4 max-w-3xl text-lg leading-relaxed">
        We looked at {count(all.chats)} public test chats. In {count(all.wrong)} of them the agent
        did not make exactly the right changes. In {count(all.said_done_while_wrong)} of those it
        still told the customer that a change was done.
      </p>
      <p className="mt-3 max-w-3xl text-lg leading-relaxed">
        Seen from the customer’s side: of {count(all.said_done)} chats with a “done” message,{' '}
        {percent(all.share_of_done_chats_that_were_wrong)} were wrong.
      </p>

      <div className="mt-8 rounded-md border border-line bg-surface">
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

      <section className="mt-10 max-w-3xl space-y-3 leading-relaxed">
        <h2 className="text-xl font-semibold">How this was counted</h2>
        <p>
          A job counts as wrong when the agent’s changes are not exactly the changes that the test
          data lists as correct. {done_rule}
        </p>
        <h2 className="pt-4 text-xl font-semibold">How good is ReallyDone itself?</h2>
        <p>
          We have not measured that yet. The test on chats it has never seen comes next, and its
          result will be shown here, good or bad. A first look at development chats is on the page{' '}
          <a href="#/how" className="text-accent underline underline-offset-2">
            How it works
          </a>
          .
        </p>
      </section>
    </div>
  )
}
