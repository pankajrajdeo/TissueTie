import { X } from 'lucide-react';
import { type ReactNode, useEffect, useRef } from 'react';

interface Props {
  open: boolean;
  title: string;
  onClose: () => void;
  children: ReactNode;
  wide?: boolean;
}

const Dialog = ({ open, title, onClose, children, wide }: Props) => {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    if (open && !el.open) el.showModal();
    if (!open && el.open) el.close();
  }, [open]);
  return (
    <dialog
      ref={ref}
      aria-label={title}
      onClose={onClose}
      onClick={(e) => e.target === ref.current && onClose()}
      className={`m-auto max-h-[88vh] w-[calc(100vw-1.5rem)] overflow-hidden rounded-lg border border-border bg-surface p-0 text-foreground shadow-float backdrop:bg-foreground/40 ${wide ? 'max-w-3xl' : 'max-w-lg'}`}
    >
      <div className="flex items-center justify-between border-b border-border px-4 py-3">
        <h2 className="text-sm">{title}</h2>
        <button type="button" className="btn btn-quiet btn-sm" onClick={onClose} aria-label="Close">
          <X className="size-4" />
        </button>
      </div>
      <div className="max-h-[calc(88vh-3.5rem)] overflow-auto p-4">{open ? children : null}</div>
    </dialog>
  );
};

export default Dialog;
