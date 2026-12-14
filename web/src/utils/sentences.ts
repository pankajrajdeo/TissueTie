const TRACE = /Traceback \(most recent call last\)|\n\s+at\s+\S+\s+\(|\n\s+File "|\bat\s+\S+:\d+:\d+\b|\bnode_modules\b/;

export const SERVER_TROUBLE =
  'Something went wrong on the server; see its log for the details.';

export const plainMessage = (message: string | null | undefined): string => {
  const text = (message ?? '').trim();
  if (!text) return SERVER_TROUBLE;
  if (TRACE.test(text)) return SERVER_TROUBLE;
  if (/^(failed|error|an error occurred)\.?$/i.test(text)) return SERVER_TROUBLE;
  return /[.!?]$/.test(text) ? text : `${text}.`;
};

export const withSection = (section: string, message: string): string => {
  const text = plainMessage(message);
  return text.includes(section) ? text : `${section}: ${text}`;
};
