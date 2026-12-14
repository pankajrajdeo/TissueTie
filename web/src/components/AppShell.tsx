import type { ReactNode } from 'react';

import type { ServerInfo } from '../api/types';
import type { Route } from '../utils/route';
import { buildHash } from '../utils/route';
import DevBanner from './DevBanner';
import { cn } from './ui/cn';

const Mark = () => (
  <svg viewBox="0 0 32 32" className="size-7" aria-hidden>
    <rect width="32" height="32" rx="7" className="fill-accent" />
    <path d="M9 10h9v9H9z" fill="none" strokeWidth="2.4" className="stroke-accent-fg" />
    <path d="M14 15h9v9h-9z" className="fill-accent-fg" />
  </svg>
);

interface Props {
  route: Route;
  projectName: string | null;
  projectId: string | null;
  development?: ServerInfo['development'];
  children: ReactNode;
}

const NavLink = ({ href, active, children }: { href: string; active: boolean; children: ReactNode }) => (
  <a
    href={href}
    aria-current={active ? 'page' : undefined}
    className={cn(
      'inline-flex min-h-9 items-center gap-1.5 whitespace-nowrap border-b-2 px-3 text-sm font-medium',
      active ? 'border-accent text-foreground' : 'border-transparent text-muted hover:text-foreground'
    )}
  >
    {children}
  </a>
);

const AppShell = ({ route, projectName, projectId, development, children }: Props) => {
  const inProject = projectId !== null;
  return (
    <div className="flex min-h-screen flex-col">
      <a
        href="#main"
        className="sr-only focus:not-sr-only focus:absolute focus:left-2 focus:top-2 focus:z-50 focus:rounded-md focus:bg-surface focus:px-3 focus:py-2"
      >
        Skip to the content
      </a>
      {development ? <DevBanner title={development.title} notes={development.notes} /> : null}
      <header className="border-b border-border bg-surface">
        <div className="mx-auto flex max-w-[1560px] flex-wrap items-center gap-x-4 gap-y-1 px-4 py-2">
          <a href="#/" className="flex items-center gap-2 text-sm font-semibold tracking-tight">
            <Mark />
            TissueTie
          </a>
          {inProject ? (
            <span className="flex min-w-0 items-center gap-2 text-sm text-muted">
              <span aria-hidden>/</span>
              <span className="truncate font-medium text-foreground" title={projectName ?? ''}>
                {projectName ?? projectId}
              </span>
            </span>
          ) : null}
          <nav
            aria-label="Main"
            className="-mx-1 ml-auto flex max-w-full items-center gap-1 overflow-x-auto px-1 max-sm:order-last max-sm:ml-0 max-sm:w-full"
          >
            {inProject ? (
              <>
                <NavLink
                  href={buildHash({ screen: 'queue', project: projectId })}
                  active={route.screen === 'queue' || route.screen === 'review'}
                >
                  Sections
                </NavLink>
                <NavLink
                  href={buildHash({ screen: 'report', project: projectId })}
                  active={route.screen === 'report'}
                >
                  Report
                </NavLink>
              </>
            ) : null}
            <NavLink
              href={buildHash({ screen: 'settings', project: projectId })}
              active={route.screen === 'settings'}
            >
              Settings
            </NavLink>
          </nav>
        </div>
      </header>
      <main id="main" className="mx-auto w-full max-w-[1560px] flex-1 px-4 py-5">
        {children}
      </main>
    </div>
  );
};

export default AppShell;
