import { bytes, download, enc, post, put, request } from './client';
import type {
  Correction,
  Detection,
  ImportFormat,
  ImportResult,
  ResidualMap,
  ExportKind,
  FolderListing,
  Job,
  Measurement,
  NewProject,
  Pair,
  Project,
  SectionDetail,
  SectionRow,
  ServerInfo,
  Settings,
  SettingsResponse,
  Limits
} from './types';

export const pairPath = (project: string, section: string, layer: string) =>
  `/projects/${enc(project)}/sections/${enc(section)}/${enc(layer)}`;

export const getServer = () => request<ServerInfo>('/server');
export const listProjects = () =>
  request<{ projects: Project[] }>('/projects');
export const getProject = (project: string) =>
  request<Project>(`/projects/${enc(project)}`);
export const openProject = (path: string) =>
  post<Project>('/projects/open', { path });
export const inspectFiles = (body: {
  tissue_image: string | null;
  molecular: string[];
  reference_image?: string;
  alignment_file?: string;
}) => post<Detection>('/projects/inspect', body);
export const createProject = (body: NewProject) =>
  post<{ project: Project; job: Job }>('/projects', body);
export const browse = (path: string) =>
  request<FolderListing>(`/files?path=${enc(path)}`);

export const getQueue = (project: string) =>
  request<{ project: string; rows: SectionRow[]; limits: Limits }>(
    `/projects/${enc(project)}/sections`
  );
export const getSection = (project: string, section: string, layer: string) =>
  request<SectionDetail>(pairPath(project, section, layer));
export const previewCorrection = (
  project: string,
  section: string,
  layer: string,
  correction: Correction,
  signal?: AbortSignal
) =>
  post<Measurement>(
    `${pairPath(project, section, layer)}/preview`,
    { correction },
    signal
  );
export const saveCorrection = (
  project: string,
  section: string,
  layer: string,
  correction: Correction,
  replaceWarp = false
) =>
  post<{ row: SectionRow; measurement: Measurement }>(
    `${pairPath(project, section, layer)}/save`,
    { correction, replace_warp: replaceWarp }
  );
export const getResidualMap = (url: string) =>
  request<ResidualMap>(url.replace(/^\/api/, ''));
export const importTransform = (
  project: string,
  section: string,
  layer: string,
  format: ImportFormat,
  text: string
) =>
  post<ImportResult>(`${pairPath(project, section, layer)}/import`, {
    format,
    text
  });
export const recordDecision = (
  project: string,
  section: string,
  layer: string,
  decision: 'accepted' | 'flagged',
  note?: string
) =>
  post<{ row: SectionRow }>(`${pairPath(project, section, layer)}/decision`, {
    decision,
    note
  });
export const proposeAgain = (project: string, items: Pair[]) =>
  post<Job>(`/projects/${enc(project)}/propose`, { items });

export const getJob = (id: string) => request<Job>(`/jobs/${enc(id)}`);
export const cancelJob = (id: string) => post<Job>(`/jobs/${enc(id)}/cancel`);

export const getSettings = (project?: string) =>
  request<SettingsResponse>(
    `/settings${project ? `?project=${enc(project)}` : ''}`
  );
export const putSettings = (values: Settings, project?: string) =>
  put<SettingsResponse>('/settings', { project, values });
export const resetSettings = (keys?: string[], project?: string) =>
  post<SettingsResponse>('/settings/reset', { project, keys });

export const exportFiles = (
  project: string,
  kind: ExportKind,
  format?: 'json' | 'csv' | 'tsv',
  items?: Pair[]
) => download(`/projects/${enc(project)}/export`, { kind, format, items });

export interface PointBuffer {
  count: number;
  total: number;
  diameterUm: number;
  x: Float32Array;
  y: Float32Array;
  code: Uint16Array;
}

export const getPoints = async (
  url: string,
  frame: 'stored' | 'start',
  signal?: AbortSignal
): Promise<PointBuffer> => {
  const join = url.includes('?') ? '&' : '?';
  const { buffer, headers } = await bytes(
    `${url.replace(/^\/api/, '')}${join}frame=${frame}`,
    signal
  );
  const { parsePointBuffer } = await import('../utils/pointBuffer');
  const parsed = parsePointBuffer(buffer);
  return {
    ...parsed,
    total: Number(headers.get('X-Point-Total') ?? parsed.count),
    diameterUm: Number(headers.get('X-Point-Diameter-Um') ?? 0)
  };
};

export const listProjectJobs = (project: string) =>
  request<{ jobs: Job[] }>(`/projects/${enc(project)}/jobs`);
