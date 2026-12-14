import type { ReactNode } from 'react';

import { cn } from './cn';

interface Props {
  title?: ReactNode;
  action?: ReactNode;
  children: ReactNode;
  className?: string;
  as?: 'section' | 'div';
  id?: string;
}

const Panel = ({ title, action, children, className, as: Tag = 'section', id }: Props) => (
  <Tag
    id={id}
    className={cn('card', className)}
    aria-labelledby={title && id ? `${id}-title` : undefined}
  >
    {title || action ? (
      <header className="flex items-center justify-between gap-3 border-b border-border px-4 py-2.5">
        <h2 id={id ? `${id}-title` : undefined} className="text-sm">
          {title}
        </h2>
        {action}
      </header>
    ) : null}
    <div className="p-4">{children}</div>
  </Tag>
);

export default Panel;
