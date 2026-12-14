import { getServer } from '../api/endpoints';
import type { ServerInfo } from '../api/types';
import { type Requested, useRequest } from './useRequest';

export const useServer = (): Requested<ServerInfo> => useRequest(() => getServer(), []);
