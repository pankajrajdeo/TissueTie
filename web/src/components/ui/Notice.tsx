import { AlertTriangle, Info, XCircle } from 'lucide-react';
import type { ReactNode } from 'react';

import { cn } from './cn';

type Tone = 'info' | 'warn' | 'error';

const LOOK: Record<Tone, { box: string; Icon: typeof Info }> = {
  info: { box: 'border-border bg-surface text-foreground', Icon: Info },
  warn: {
    box: 'border-strong bg-surface text-foreground',
    Icon: AlertTriangle
  },
  error: { box: 'border-danger bg-surface text-foreground', Icon: XCircle }
};

const Notice = ({
  tone = 'info',
  children,
  action,
  className
}: {
  tone?: Tone;
  children: ReactNode;
  action?: ReactNode;
  className?: string;
}) => {
  const { box, Icon } = LOOK[tone];
  return (
    <div
      role={tone === 'error' ? 'alert' : 'status'}
      className={cn('flex items-start gap-2.5 rounded-md border px-3 py-2.5 text-sm', box, className)}
    >
      <Icon
        aria-hidden
        className={cn(
          'mt-0.5 size-4 shrink-0',
          tone === 'error' ? 'text-danger' : 'text-muted'
        )}
      />
      <div className="min-w-0 flex-1">{children}</div>
      {action}
    </div>
  );
};

export default Notice;
