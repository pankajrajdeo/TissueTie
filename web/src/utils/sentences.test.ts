import { describe, expect, it } from 'vitest';

import { SERVER_TROUBLE, plainMessage, withSection } from './sentences';

describe('failure sentences', () => {
  it('never shows a bare failure word', () => {
    for (const bare of ['Failed', 'failed.', 'Error', '', '   ', null, undefined])
      expect(plainMessage(bare as string)).toBe(SERVER_TROUBLE);
  });

  it('never shows a stack trace', () => {
    const python = 'Traceback (most recent call last):\n  File "x.py", line 3, in <module>\nValueError: bad';
    const node = 'TypeError: x is not a function\n    at run (/srv/app.js:10:5)';
    expect(plainMessage(python)).toBe(SERVER_TROUBLE);
    expect(plainMessage(node)).toBe(SERVER_TROUBLE);
  });

  it('keeps a real sentence and ends it with a full stop', () => {
    const s = 'VUILD102MA: the error is 41 µm, above the 28 µm limit. Nudge it';
    expect(plainMessage(s)).toBe(`${s}.`);
    expect(plainMessage('Done.')).toBe('Done.');
  });

  it('puts the section in front of a message that does not name it', () => {
    expect(withSection('LC2', 'The step could not run.')).toBe('LC2: The step could not run.');
    expect(withSection('LC2', 'LC2 could not run.')).toBe('LC2 could not run.');
  });
});
