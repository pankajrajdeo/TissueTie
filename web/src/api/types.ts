import {
  type Infer,
  REASON_CODES,
  WINDOW_STATES,
  candidateShape,
  crossCheckShape,
  detailShape,
  detectionShape,
  errorStatsShape,
  imageShape,
  jobShape,
  limitsShape,
  measurementShape,
  orientationShape,
  pixelSizeShape,
  pointsShape,
  projectShape,
  qualityShape,
  reasonShape,
  residualMapShape,
  residualShape,
  rowShape,
  windowShape
} from './shapes';

export type Tier =
  | 'nucleus_verified'
  | 'tissue_verified'
  | 'region_level'
  | 'pending';
export type Unit = 'spot' | 'bin' | 'cell';
export type Platform =
  | 'visium'
  | 'visium_hd'
  | 'xenium'
  | 'cell_table'
  | 'unknown';
export type Status = 'verified' | 'needs_review' | 'accepted' | 'flagged';
export type ReasonCode = (typeof REASON_CODES)[number];
export type Reason = Infer<typeof reasonShape>;
export type Limits = Infer<typeof limitsShape>;

export type SectionRow = Infer<typeof rowShape>;

export type Candidate = Infer<typeof candidateShape>;
export type CrossCheck = Infer<typeof crossCheckShape>;
export type Residual = Infer<typeof residualShape>;
export type ImageInfo = Infer<typeof imageShape>;
export type PointsInfo = Infer<typeof pointsShape>;

export type SectionDetail = Infer<typeof detailShape>;

export type Correction =
  | {
      nudge_um?: [number, number];
      flip?: 'x' | 'y';
      rotate_deg?: 90 | 180 | 270;
    }
  | { landmarks: number[][] }
  | { matrix: number[][] };

export type Measurement = Infer<typeof measurementShape>;

export type Project = Infer<typeof projectShape>;

export type FileRole =
  | 'tissue_image'
  | 'positions'
  | 'counts'
  | 'cells'
  | 'scale_factors'
  | 'reference_image'
  | 'alignment_file'
  | 'other';

export type Detection = Infer<typeof detectionShape>;

export interface NewProject {
  name: string;
  folder: string;
  sections: {
    name: string | null;
    tissue_image: string;
    molecular: string[];
    reference_image?: string;
    alignment_file?: string;
  }[];
}

export interface FolderListing {
  path: string;
  parent: string | null;
  entries: {
    name: string;
    kind: 'dir' | 'file';
    size: number | null;
    role: string | null;
  }[];
}

export type Job = Infer<typeof jobShape>;

export type SettingValue = string | number | boolean | string[];
export type Settings = Record<string, SettingValue>;

export interface SettingField {
  key: string;
  group:
    | 'limits'
    | 'methods'
    | 'overlay'
    | 'display'
    | 'export'
    | 'review'
    | 'shortcuts';
  label: string;
  description: string;
  type: 'number' | 'integer' | 'boolean' | 'choice' | 'list' | 'key';
  unit: string | null;
  min?: number;
  max?: number;
  choices?: (string | number)[];
  default: SettingValue;
}

export interface Choice {
  id: string;
  label: string;
  installed: boolean;
  note: string | null;
}

export type Orientation = Infer<typeof orientationShape>;
export type PixelSize = Infer<typeof pixelSizeShape>;
export type ErrorStats = Infer<typeof errorStatsShape>;
export type Quality = Infer<typeof qualityShape>;
export type WindowState = (typeof WINDOW_STATES)[number];
export type ResidualWindow = Infer<typeof windowShape>;
export type ResidualMap = Infer<typeof residualMapShape>;

export type ImportFormat = 'explorer_csv' | 'tissuetie_record';

export interface ImportResult {
  format: ImportFormat;
  matrix: number[][];
  measurement: Measurement;
}

export interface Capabilities {
  residual_map?: boolean;
  import_formats?: string[];
  export_kinds?: string[];
}

export interface ServerInfo {
  name: string;
  version: string;
  config_file: string;
  user_config_file: string;
  capabilities?: Capabilities | null;
  development?: { title: string; notes: string[] } | null;
}

export interface SettingsResponse {
  scope: 'project' | 'user';
  file: string;
  values: Settings;
  defaults: Settings;
  fields: SettingField[];
  available: { components: Choice[] };
}

export type ExportKind =
  | 'transforms'
  | 'explorer_csv'
  | 'space_ranger_json'
  | 'summary';

export interface Pair {
  section: string;
  layer: string;
}
