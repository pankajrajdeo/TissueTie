import { ImageOff } from 'lucide-react';

import { url } from '../api/client';
import { cn } from './ui/cn';

const Thumb = ({
  src,
  alt,
  className
}: {
  src: string | null;
  alt: string;
  className?: string;
}) => (
  <div
    className={cn(
      'flex size-14 shrink-0 items-center justify-center overflow-hidden rounded-md border border-border bg-sunken',
      className
    )}
  >
    {src ? (
      <img src={url(src)} alt={alt} loading="lazy" className="size-full object-contain" />
    ) : (
      <>
        <ImageOff className="size-4 text-subtle" aria-hidden />
        <span className="sr-only">No picture for {alt}</span>
      </>
    )}
  </div>
);

export default Thumb;
