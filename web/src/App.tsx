import { useEffect, useRef, useState } from 'react'
import { Demo } from './pages/Demo'
import { HowItWorks } from './pages/HowItWorks'
import { Limits } from './pages/Limits'
import { Results } from './pages/Results'
import { TryIt } from './pages/TryIt'

const PAGES = [
  { path: '#/', name: 'Demo', Page: Demo },
  { path: '#/try', name: 'Try it', Page: TryIt },
  { path: '#/results', name: 'Results', Page: Results },
  { path: '#/how', name: 'How it works', Page: HowItWorks },
  { path: '#/limits', name: 'Limits', Page: Limits },
]

const currentPage = () => PAGES.find((page) => page.path === window.location.hash) ?? PAGES[0]

export function App() {
  const [page, setPage] = useState(currentPage)
  const main = useRef<HTMLElement>(null)

  useEffect(() => {
    const change = () => {
      setPage(currentPage())
      window.scrollTo(0, 0)
      main.current?.focus({ preventScroll: true }) // a screen reader starts at the new page
    }
    window.addEventListener('hashchange', change)
    return () => window.removeEventListener('hashchange', change)
  }, [])

  useEffect(() => {
    document.title = page.path === '#/' ? 'ReallyDone' : `${page.name} · ReallyDone`
  }, [page])

  return (
    <div className="mx-auto flex min-h-screen max-w-[86rem] flex-col px-4 sm:px-8">
      <header className="flex flex-wrap items-center justify-between gap-x-8 gap-y-1 border-b border-line py-3">
        <a href="#/" className="text-lg font-bold tracking-tight">
          ReallyDone
        </a>
        <nav aria-label="Pages" className="-mx-2 flex flex-wrap">
          {PAGES.map(({ path, name }) => (
            <a
              key={path}
              href={path}
              aria-current={path === page.path ? 'page' : undefined}
              className={`px-2 py-2.5 text-sm font-medium sm:px-3 ${
                path === page.path
                  ? 'text-ink underline decoration-accent decoration-2 underline-offset-8'
                  : 'text-muted hover:text-ink'
              }`}
            >
              {name}
            </a>
          ))}
        </nav>
      </header>
      <main ref={main} tabIndex={-1} className="flex-1 py-8 outline-none sm:py-10">
        <page.Page />
      </main>
      <footer className="flex flex-wrap gap-x-6 gap-y-1 border-t border-line py-5 text-sm text-muted">
        <span>Test data: tau-bench by Sierra (MIT licence). All customers are simulated.</span>
        <a
          href="https://github.com/2ViShAlv1/reallydone"
          className="text-accent underline underline-offset-2"
        >
          Code on GitHub
        </a>
      </footer>
    </div>
  )
}
