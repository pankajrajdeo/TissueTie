import { Check, Copy } from 'lucide-react';
import { useState } from 'react';

import { plainMessage } from '../utils/sentences';

const MethodsParagraph = ({ text }: { text: string }) => {
  const [state, setState] = useState<'idle' | 'copied' | 'failed'>('idle');
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(text);
      setState('copied');
    } catch {
      setState('failed');
    }
    setTimeout(() => setState('idle'), 2500);
  };
  return (
    <div className="flex flex-col gap-3">
      <p className="m-0 max-w-prose select-text text-sm leading-relaxed" data-testid="methods-text">
        {text}
      </p>
      <div className="flex items-center gap-3">
        <button type="button" className="btn btn-sm" onClick={() => void copy()}>
          {state === 'copied' ? <Check className="size-4" aria-hidden /> : <Copy className="size-4" aria-hidden />}
          Copy paragraph
        </button>
        <span className="text-xs text-muted" role="status">
          {state === 'copied'
            ? 'Copied.'
            : state === 'failed'
              ? plainMessage('The browser would not copy it; select the text above and copy it by hand.')
              : 'Built from this project’s own settings and numbers.'}
        </span>
      </div>
    </div>
  );
};

export default MethodsParagraph;
