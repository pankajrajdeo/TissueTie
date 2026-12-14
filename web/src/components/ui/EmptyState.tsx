import type { ReactNode } from 'react';

const EmptyState = ({
  title,
  children,
  action,
  icon
}: {
  title: string;
  children?: ReactNode;
  action?: ReactNode;
  icon?: ReactNode;
}) => (
  <div className="flex flex-col items-center gap-2 px-6 py-12 text-center">
    {icon ? <div className="text-subtle">{icon}</div> : null}
    <h2 className="text-sm">{title}</h2>
    {children ? <p className="max-w-md text-sm text-muted">{children}</p> : null}
    {action ? <div className="mt-2">{action}</div> : null}
  </div>
);

export default EmptyState;
