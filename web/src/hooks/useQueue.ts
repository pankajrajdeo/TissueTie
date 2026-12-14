import { getQueue } from '../api/endpoints';
import { useRequest } from './useRequest';

export const useQueue = (project: string) =>
  useRequest(() => getQueue(project), [project]);
