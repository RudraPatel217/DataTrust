import type {
  AnalysisJob,
  AuthSession,
  CleaningSuggestion,
  DatasetDetail,
  DatasetPreview,
  DatasetSummary,
  DatasetVersionSummary,
  DetectedIssue,
  DriftReport,
  PaginatedResponse,
  QualityReport,
  SessionInfo,
  UserPublic,
  ValidationRule,
} from "./types";

const API_BASE =
  process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000/api/v1";

export class ApiError extends Error {
  status: number;
  constructor(message: string, status: number) {
    super(message);
    this.status = status;
  }
}

let csrfTokenMemory: string | null = null;

export function setCsrfToken(token: string | null): void {
  csrfTokenMemory = token;
}

export function getCsrfToken(): string | null {
  return csrfTokenMemory;
}

async function request<T>(
  path: string,
  options: RequestInit = {}
): Promise<T> {
  const method = (options.method || "GET").toUpperCase();
  const headers = new Headers(options.headers || {});

  if (
    !headers.has("Content-Type") &&
    options.body &&
    !(options.body instanceof FormData)
  ) {
    headers.set("Content-Type", "application/json");
  }

  if (["POST", "PUT", "PATCH", "DELETE"].includes(method) && csrfTokenMemory) {
    headers.set("X-CSRF-Token", csrfTokenMemory);
  }

  const res = await fetch(`${API_BASE}${path}`, {
    ...options,
    headers,
    credentials: "include",
  });

  if (!res.ok) {
    let detail = `Request failed (${res.status})`;
    try {
      const errJson = await res.json();
      if (typeof errJson.detail === "string") {
        detail = errJson.detail;
      } else if (Array.isArray(errJson.detail) && errJson.detail[0]?.msg) {
        detail = errJson.detail[0].msg;
      }
    } catch {
      // ignore non-JSON error bodies
    }
    throw new ApiError(detail, res.status);
  }

  if (res.status === 204) {
    return undefined as T;
  }
  return (await res.json()) as T;
}

export const api = {
  getApiBase: () => API_BASE,

  // Auth
  register: (payload: {
    email: string;
    full_name: string;
    organization?: string | null;
    password: string;
  }) =>
    request<UserPublic>("/auth/register", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  login: async (payload: { email: string; password: string }) => {
    const res = await request<AuthSession>("/auth/login", {
      method: "POST",
      body: JSON.stringify(payload),
    });
    setCsrfToken(res.csrf_token);
    return res;
  },

  logout: async () => {
    try {
      await request<{ message: string }>("/auth/logout", { method: "POST" });
    } finally {
      setCsrfToken(null);
    }
  },

  me: async () => {
    const res = await request<AuthSession>("/auth/me");
    setCsrfToken(res.csrf_token);
    return res;
  },

  updateProfile: (payload: { full_name?: string; organization?: string | null }) =>
    request<UserPublic>("/auth/profile", {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),

  changePassword: (payload: { current_password: string; new_password: string }) =>
    request<{ message: string }>("/auth/password/change", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  requestPasswordReset: (email: string) =>
    request<{ message: string }>("/auth/password-reset/request", {
      method: "POST",
      body: JSON.stringify({ email }),
    }),

  confirmPasswordReset: (payload: { token: string; new_password: string }) =>
    request<{ message: string }>("/auth/password-reset/confirm", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  listSessions: () => request<SessionInfo[]>("/auth/sessions"),
  revokeOtherSessions: () =>
    request<{ message: string }>("/auth/sessions/revoke-others", { method: "POST" }),

  // Datasets
  listDatasets: (page = 1, pageSize = 20) =>
    request<PaginatedResponse<DatasetSummary>>(
      `/datasets?page=${page}&page_size=${pageSize}`
    ),

  getDataset: (id: string) => request<DatasetDetail>(`/datasets/${id}`),

  deleteDataset: (id: string) =>
    request<{ message: string }>(`/datasets/${id}`, { method: "DELETE" }),

  previewDataset: (id: string, versionId?: string, page = 1, pageSize = 25) => {
    const params = new URLSearchParams({
      page: String(page),
      page_size: String(pageSize),
    });
    if (versionId) params.set("version_id", versionId);
    return request<DatasetPreview>(`/datasets/${id}/preview?${params.toString()}`);
  },

  uploadDatasetWithProgress: (
    formData: FormData,
    onProgress: (percent: number) => void
  ): Promise<DatasetDetail> =>
    new Promise((resolve, reject) => {
      const xhr = new XMLHttpRequest();
      xhr.open("POST", `${API_BASE}/datasets/upload`, true);
      xhr.withCredentials = true;
      if (csrfTokenMemory) {
        xhr.setRequestHeader("X-CSRF-Token", csrfTokenMemory);
      }
      xhr.upload.onprogress = (evt) => {
        if (evt.lengthComputable) {
          onProgress(Math.round((evt.loaded / evt.total) * 100));
        }
      };
      xhr.onload = () => {
        if (xhr.status >= 200 && xhr.status < 300) {
          try {
            resolve(JSON.parse(xhr.responseText) as DatasetDetail);
          } catch {
            reject(new ApiError("Invalid server response", xhr.status));
          }
        } else {
          let detail = `Upload failed (${xhr.status})`;
          try {
            const parsed = JSON.parse(xhr.responseText);
            if (typeof parsed.detail === "string") detail = parsed.detail;
          } catch {
            // ignore
          }
          reject(new ApiError(detail, xhr.status));
        }
      };
      xhr.onerror = () => reject(new ApiError("Network error during upload", 0));
      xhr.send(formData);
    }),

  // Profiling & Quality
  getProfiling: (id: string, versionId?: string) =>
    request<QualityReport>(
      `/datasets/${id}/profiling${versionId ? `?version_id=${versionId}` : ""}`
    ),

  runQualityAnalysis: (
    id: string,
    payload: { version_id?: string; weights?: Record<string, number>; run_async?: boolean } = {}
  ) =>
    request<AnalysisJob>(`/datasets/${id}/analyze/quality`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  getQualityReport: (id: string, versionId?: string) =>
    request<QualityReport>(
      `/datasets/${id}/quality${versionId ? `?version_id=${versionId}` : ""}`
    ),

  listIssues: (id: string, versionId?: string, category?: string) => {
    const params = new URLSearchParams({ page: "1", page_size: "100" });
    if (versionId) params.set("version_id", versionId);
    if (category) params.set("category", category);
    return request<PaginatedResponse<DetectedIssue>>(
      `/datasets/${id}/issues?${params.toString()}`
    );
  },

  listJobs: (id: string) => request<AnalysisJob[]>(`/datasets/${id}/jobs`),
  getJob: (jobId: string) => request<AnalysisJob>(`/jobs/${jobId}`),

  // Validation rules
  listValidationRules: (id: string) =>
    request<ValidationRule[]>(`/datasets/${id}/validation-rules`),

  createValidationRule: (
    id: string,
    payload: {
      name: string;
      rule_type: string;
      column_name?: string | null;
      severity: "info" | "warning" | "error";
      config: Record<string, unknown>;
    }
  ) =>
    request<ValidationRule>(`/datasets/${id}/validation-rules`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  deleteValidationRule: (id: string, ruleId: string) =>
    request<{ message: string }>(`/datasets/${id}/validation-rules/${ruleId}`, {
      method: "DELETE",
    }),

  // Duplicates
  runDuplicateDetection: (
    id: string,
    payload: {
      version_id?: string;
      columns?: string[] | null;
      trim_whitespace: boolean;
      case_insensitive: boolean;
      strip_punctuation: boolean;
      enable_fuzzy: boolean;
      fuzzy_threshold: number;
    }
  ) =>
    request<AnalysisJob>(`/datasets/${id}/analyze/duplicates`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  getDuplicateReport: (id: string, versionId?: string) =>
    request<QualityReport>(
      `/datasets/${id}/duplicates${versionId ? `?version_id=${versionId}` : ""}`
    ),

  // Anomalies
  runAnomalyDetection: (
    id: string,
    payload: {
      version_id?: string;
      columns: string[];
      contamination: number;
      n_estimators?: number;
    }
  ) =>
    request<AnalysisJob>(`/datasets/${id}/analyze/anomalies`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  getAnomalyReport: (id: string, versionId?: string) =>
    request<QualityReport>(
      `/datasets/${id}/anomalies${versionId ? `?version_id=${versionId}` : ""}`
    ),

  // Drift
  compareDrift: (
    id: string,
    payload: {
      reference_dataset_id: string;
      reference_version_id?: string;
      target_version_id?: string;
      psi_threshold: number;
      ks_alpha: number;
      missing_delta_threshold: number;
      categorical_js_threshold: number;
    }
  ) =>
    request<DriftReport>(`/datasets/${id}/drift/compare`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  listDriftReports: (id: string) =>
    request<DriftReport[]>(`/datasets/${id}/drift`),

  // Cleaning
  generateRecommendations: (id: string, versionId?: string) =>
    request<CleaningSuggestion[]>(
      `/datasets/${id}/cleaning/recommendations${versionId ? `?version_id=${versionId}` : ""}`,
      { method: "POST" }
    ),

  listCleaningSuggestions: (id: string, versionId?: string) =>
    request<CleaningSuggestion[]>(
      `/datasets/${id}/cleaning/suggestions${versionId ? `?version_id=${versionId}` : ""}`
    ),

  reviewCleaningSuggestion: (
    id: string,
    suggestionId: string,
    decision: "approved" | "rejected"
  ) =>
    request<CleaningSuggestion>(
      `/datasets/${id}/cleaning/suggestions/${suggestionId}/review`,
      {
        method: "POST",
        body: JSON.stringify({ decision }),
      }
    ),

  applyCleaning: (id: string, versionId?: string) =>
    request<DatasetVersionSummary>(`/datasets/${id}/cleaning/apply`, {
      method: "POST",
      body: JSON.stringify({ version_id: versionId || null }),
    }),

  // Reports
  listAllReports: (id: string) =>
    request<{ quality_reports: QualityReport[]; drift_reports: DriftReport[] }>(
      `/datasets/${id}/reports`
    ),

  getExportDatasetUrl: (id: string, format: "csv" | "xlsx", versionId?: string) => {
    const params = new URLSearchParams({ format });
    if (versionId) params.set("version_id", versionId);
    return `${API_BASE}/datasets/${id}/export?${params.toString()}`;
  },

  getExportReportUrl: (id: string, format: "json" | "xlsx", versionId?: string) => {
    const params = new URLSearchParams({ format });
    if (versionId) params.set("version_id", versionId);
    return `${API_BASE}/datasets/${id}/reports/export?${params.toString()}`;
  },
};
