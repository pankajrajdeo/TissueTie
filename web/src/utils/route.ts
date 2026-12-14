export type Route =
  | { screen: 'start' }
  | { screen: 'queue'; project: string }
  | { screen: 'review'; project: string; section: string; layer: string }
  | { screen: 'report'; project: string }
  | { screen: 'settings'; project: string | null };

const decode = (value: string) => {
  try {
    return decodeURIComponent(value);
  } catch {
    return value;
  }
};

export const parseHash = (hash: string): Route => {
  const parts = hash
    .replace(/^#\/?/, '')
    .split('?')[0]
    .split('/')
    .filter(Boolean)
    .map(decode);
  if (parts[0] === 'settings') return { screen: 'settings', project: null };
  if (parts[0] === 'p' && parts[1]) {
    const project = parts[1];
    if (parts[2] === 'review' && parts[3] && parts[4])
      return { screen: 'review', project, section: parts[3], layer: parts[4] };
    if (parts[2] === 'report') return { screen: 'report', project };
    if (parts[2] === 'settings') return { screen: 'settings', project };
    return { screen: 'queue', project };
  }
  return { screen: 'start' };
};

const e = encodeURIComponent;

export const buildHash = (route: Route): string => {
  switch (route.screen) {
    case 'start':
      return '#/';
    case 'queue':
      return `#/p/${e(route.project)}/queue`;
    case 'report':
      return `#/p/${e(route.project)}/report`;
    case 'review':
      return `#/p/${e(route.project)}/review/${e(route.section)}/${e(route.layer)}`;
    case 'settings':
      return route.project ? `#/p/${e(route.project)}/settings` : '#/settings';
  }
};

export const projectOf = (route: Route): string | null =>
  route.screen === 'start'
    ? null
    : route.screen === 'settings'
      ? route.project
      : route.project;
