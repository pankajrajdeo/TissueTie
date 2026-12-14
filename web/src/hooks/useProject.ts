import { getProject } from '../api/endpoints';
import { useRequest } from './useRequest';

export const useProject = (project: string | null) =>
  useRequest(project ? () => getProject(project) : null, [project]);
