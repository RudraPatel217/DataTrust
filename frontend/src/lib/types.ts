export interface UserPublic {
  id: string;
  email: string;
  full_name: string;
  organization: string | null;
  role: string;
  is_active: boolean;
  created_at: string;
}

export interface AuthSession {
  user: UserPublic;
  csrf_token: string;
  expires_at: string;
}

export interface SessionInfo {
  id: string;
  ip_address: string | null;
  user_agent: string | null;
  created_at: string;
  last_seen_at: string;
  expires_at: string;
  is_current: boolean;
}

export interface ColumnSchema {
  name: string;
  dtype: string;
  nullable: boolean;
}

export interface DatasetVersionSummary {
  id: string;
  dataset_id: string;
  version_number: number;
  source_type: "raw_upload" | "cleaned";
  parent_version_id: string | null;
  file_sha256: string;
  file_size_bytes: number;
  row_count: number;
  column_count: number;
  columns_schema: ColumnSchema[];
  cleaning_summary: Record<string, unknown> | null;
  created_at: string;
}

export interface DatasetSummary {
  id: string;
  name: string;
  description: string | null;
  original_filename: string;
  file_format: "csv" | "xlsx";
  status: string;
  retention_days: number;
  expires_at: string | null;
  created_at: string;
  updated_at: string;
  latest_version: DatasetVersionSummary | null;
}

export interface DatasetDetail extends DatasetSummary {
  versions: DatasetVersionSummary[];
}

export interface PaginatedResponse<T> {
  items: T[];
  total: number;
  page: number;
  page_size: number;
}

export interface DatasetPreview {
  dataset_id: string;
  version_id: string;
  version_number: number;
  total_rows: number;
  total_columns: number;
  page: number;
  page_size: number;
  columns: string[];
  rows: Record<string, unknown>[];
}

export interface AnalysisJob {
  id: string;
  dataset_id: string;
  dataset_version_id: string;
  job_type: string;
  status: "queued" | "running" | "completed" | "failed";
  config: Record<string, unknown>;
  error_message: string | null;
  started_at: string | null;
  completed_at: string | null;
  created_at: string;
}

export interface QualityReport {
  id: string;
  dataset_id: string;
  dataset_version_id: string;
  job_id: string | null;
  report_type: string;
  analysis_version: string;
  overall_score: number | null;
  dimension_scores: Record<string, unknown> | null;
  summary: Record<string, unknown>;
  details: Record<string, unknown>;
  created_at: string;
}

export interface ValidationRule {
  id: string;
  dataset_id: string;
  name: string;
  rule_type: string;
  column_name: string | null;
  severity: "info" | "warning" | "error";
  config: Record<string, unknown>;
  is_enabled: boolean;
  created_at: string;
  updated_at: string;
}

export interface DetectedIssue {
  id: string;
  dataset_id: string;
  dataset_version_id: string;
  report_id: string | null;
  rule_id: string | null;
  category: string;
  severity: string;
  column_name: string | null;
  row_indices: number[];
  affected_count: number;
  confidence: number | null;
  explanation: string;
  sample_values: unknown[];
  created_at: string;
}

export interface DriftReport {
  id: string;
  reference_dataset_id: string;
  reference_version_id: string;
  target_dataset_id: string;
  target_version_id: string;
  overall_drift_detected: boolean;
  drifted_column_count: number;
  thresholds: Record<string, number>;
  column_results: Array<{
    column: string;
    column_type: "numerical" | "categorical";
    drift_detected: boolean;
    ref_missing_rate: number;
    target_missing_rate: number;
    missing_rate_delta: number;
    metrics: Record<string, unknown>;
    explanation: string;
  }>;
  summary: Record<string, unknown>;
  created_at: string;
}

export interface CleaningSuggestion {
  id: string;
  dataset_id: string;
  dataset_version_id: string;
  action_type: string;
  column_name: string | null;
  affected_rows: number;
  rationale: string;
  parameters: Record<string, unknown>;
  preview_diff: Array<Record<string, unknown>>;
  status: "pending" | "approved" | "rejected" | "applied";
  reviewed_at: string | null;
  applied_version_id: string | null;
  created_at: string;
}
