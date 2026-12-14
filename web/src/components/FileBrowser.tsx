import { File, Folder, Loader2 } from 'lucide-react';
import { useEffect, useState } from 'react';

import { browse } from '../api/endpoints';
import type { FolderListing } from '../api/types';
import Dialog from './ui/Dialog';
import Notice from './ui/Notice';

interface Props {
  open: boolean;
  title: string;
  start: string;
  allow: 'file' | 'folder' | 'both';
  onPick: (path: string) => void;
  onClose: () => void;
}

const join = (dir: string, name: string) => (dir.endsWith('/') ? `${dir}${name}` : `${dir}/${name}`);

const FileBrowser = ({ open, title, start, allow, onPick, onClose }: Props) => {
  const [listing, setListing] = useState<FolderListing | null>(null);
  const [path, setPath] = useState(start);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    if (open) setPath(start.includes('/') ? start.replace(/\/[^/]*$/, '') || '/' : '');
  }, [open]);

  useEffect(() => {
    if (!open) return;
    let alive = true;
    setLoading(true);
    browse(path)
      .then((l) => {
        if (!alive) return;
        setListing(l);
        setError(null);
      })
      .catch((e: Error) => alive && setError(e.message))
      .finally(() => alive && setLoading(false));
    return () => {
      alive = false;
    };
  }, [open, path]);

  return (
    <Dialog open={open} title={title} onClose={onClose}>
      <div className="flex flex-col gap-3">
        <div className="flex items-center gap-2">
          <button type="button" className="btn btn-sm" disabled={!listing?.parent} onClick={() => listing?.parent !== null && listing && setPath(listing.parent!)}>
            Up
          </button>
          <code className="min-w-0 flex-1 truncate rounded bg-sunken px-2 py-1 font-mono text-xs" title={listing?.path}>
            {listing?.path ?? path}
          </code>
          {loading ? <Loader2 className="size-4 animate-spin text-muted motion-reduce:animate-none" aria-label="Loading" /> : null}
        </div>
        {error ? <Notice tone="error">{error}</Notice> : null}
        <ul className="m-0 max-h-[46vh] list-none divide-y divide-border overflow-auto rounded-md border border-border p-0">
          {listing?.entries.length === 0 ? <li className="px-3 py-4 text-sm text-muted">This folder is empty.</li> : null}
          {listing?.entries.map((e) => (
            <li key={e.name}>
              <button
                type="button"
                className="flex w-full items-center gap-2 px-3 py-2 text-left text-sm hover:bg-sunken disabled:cursor-not-allowed disabled:opacity-60"
                disabled={e.kind === 'file' && allow === 'folder'}
                onClick={() => (e.kind === 'dir' ? setPath(join(listing.path, e.name)) : onPick(join(listing.path, e.name)))}
              >
                {e.kind === 'dir' ? <Folder className="size-4 shrink-0 text-accent" aria-hidden /> : <File className="size-4 shrink-0 text-subtle" aria-hidden />}
                <span className="min-w-0 flex-1 truncate">{e.name}</span>
                {e.role ? <span className="rounded bg-accent-soft px-1.5 py-0.5 text-xs text-foreground">{e.role.replace(/_/g, ' ')}</span> : null}
              </button>
            </li>
          ))}
        </ul>
        {allow !== 'file' && listing ? (
          <button type="button" className="btn btn-primary self-start" onClick={() => onPick(listing.path)}>
            Use this folder
          </button>
        ) : null}
      </div>
    </Dialog>
  );
};

export default FileBrowser;
