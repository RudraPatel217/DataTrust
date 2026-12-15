"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { ChevronLeft, ChevronRight, Trash2 } from "lucide-react";
import { AppShell } from "@/components/layout/AppShell";
import { Card, CardHeader } from "@/components/ui/Card";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { Select } from "@/components/ui/Input";
import { Alert } from "@/components/ui/Alert";
import { api, ApiError } from "@/lib/api";
import type { DatasetDetail, DatasetPreview } from "@/lib/types";
import { formatBytes, formatDateTime } from "@/lib/validation";

export default function DatasetDetailPage() {
  const params = useParams<{ id: string }>();
  const router = useRouter();
  const datasetId = params.id;

  const [dataset, setDataset] = useState<DatasetDetail | null>(null);
  const [selectedVersionId, setSelectedVersionId] = useState<string>("");
  const [preview, setPreview] = useState<DatasetPreview | null>(null);
  const [page, setPage] = useState(1);
  const [loading, setLoading] = useState(true);
  const [deleting, setDeleting] = useState(false);
  const [confirmDelete, setConfirmDelete] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    api
      .getDataset(datasetId)
      .then((ds) => {
        if (!active) return;
        setDataset(ds);
        setSelectedVersionId(ds.latest_version?.id || ds.versions[0]?.id || "");
      })
      .catch((err) => {
        if (active) setError(err instanceof ApiError ? err.message : "Failed to load dataset.");
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [datasetId]);

  useEffect(() => {
    if (!selectedVersionId) return;
    let active = true;
    api
      .previewDataset(datasetId, selectedVersionId, page, 25)
      .then((prev) => {
        if (active) setPreview(prev);
      })
      .catch((err) => {
        if (active) setError(err instanceof ApiError ? err.message : "Failed to load preview.");
      });
    return () => {
      active = false;
    };
  }, [datasetId, selectedVersionId, page]);

  const handleDelete = async () => {
    setDeleting(true);
    try {
      await api.deleteDataset(datasetId);
      router.push("/dashboard");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to delete dataset.");
      setDeleting(false);
    }
  };

  const activeVersion = dataset?.versions.find((v) => v.id === selectedVersionId);
  const totalPages = preview ? Math.max(1, Math.ceil(preview.total_rows / preview.page_size)) : 1;

  return (
    <AppShell datasetId={datasetId} datasetName={dataset?.name}>
      <div className="space-y-6">
        {error && <Alert tone="error">{error}</Alert>}

        {loading || !dataset ? (
          <Card>
            <p className="py-8 text-center text-sm text-slate-400">Loading dataset details...</p>
          </Card>
        ) : (
          <>
            <div className="flex flex-wrap items-start justify-between gap-4">
              <div>
                <div className="flex flex-wrap items-center gap-2.5">
                  <h1 className="text-2xl font-semibold text-slate-100">{dataset.name}</h1>
                  <Badge tone="info">{dataset.file_format.toUpperCase()}</Badge>
                  {activeVersion && (
                    <Badge tone={activeVersion.source_type === "cleaned" ? "success" : "neutral"}>
                      v{activeVersion.version_number} ({activeVersion.source_type})
                    </Badge>
                  )}
                </div>
                <p className="mt-1 text-sm text-slate-400">
                  {dataset.description || `Original file: ${dataset.original_filename}`}
                </p>
              </div>

              <div className="flex flex-wrap items-center gap-2">
                {!confirmDelete ? (
                  <Button variant="danger" size="sm" onClick={() => setConfirmDelete(true)}>
                    <Trash2 className="h-3.5 w-3.5" strokeWidth={1.5} />
                    Delete dataset
                  </Button>
                ) : (
                  <div className="flex items-center gap-2 rounded-lg border border-rose-500/30 bg-rose-500/10 px-3 py-1.5">
                    <span className="text-xs text-rose-200">Confirm permanent delete?</span>
                    <Button variant="danger" size="sm" loading={deleting} onClick={handleDelete}>
                      Delete
                    </Button>
                    <Button variant="ghost" size="sm" onClick={() => setConfirmDelete(false)}>
                      Cancel
                    </Button>
                  </div>
                )}
              </div>
            </div>

            <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
              <Card>
                <p className="text-xs text-slate-400">Rows</p>
                <p className="mt-1.5 text-xl font-semibold tabular-nums">
                  {(activeVersion?.row_count ?? 0).toLocaleString()}
                </p>
              </Card>
              <Card>
                <p className="text-xs text-slate-400">Columns</p>
                <p className="mt-1.5 text-xl font-semibold tabular-nums">
                  {activeVersion?.column_count ?? 0}
                </p>
              </Card>
              <Card>
                <p className="text-xs text-slate-400">Stored size</p>
                <p className="mt-1.5 text-xl font-semibold tabular-nums">
                  {formatBytes(activeVersion?.file_size_bytes ?? 0)}
                </p>
              </Card>
              <Card>
                <p className="text-xs text-slate-400">Retention expires</p>
                <p className="mt-1.5 text-sm font-medium tabular-nums text-slate-200">
                  {formatDateTime(dataset.expires_at)}
                </p>
              </Card>
            </div>

            <Card>
              <CardHeader
                title="Version history & actions"
                description="Raw uploaded versions remain immutable; approved cleaning generates a new version"
                action={
                  <div className="w-56">
                    <Select
                      label="Inspect version"
                      value={selectedVersionId}
                      onChange={(e) => {
                        setSelectedVersionId(e.target.value);
                        setPage(1);
                      }}
                    >
                      {dataset.versions.map((v) => (
                        <option key={v.id} value={v.id}>
                          v{v.version_number} — {v.source_type} ({v.row_count} rows)
                        </option>
                      ))}
                    </Select>
                  </div>
                }
              />
              <div className="flex flex-wrap gap-2">
                <Link href={`/datasets/${datasetId}/profiling`}>
                  <Button variant="secondary" size="sm">View profiling</Button>
                </Link>
                <Link href={`/datasets/${datasetId}/quality`}>
                  <Button variant="secondary" size="sm">Run quality & rules</Button>
                </Link>
                <Link href={`/datasets/${datasetId}/duplicates`}>
                  <Button variant="secondary" size="sm">Detect duplicates</Button>
                </Link>
                <Link href={`/datasets/${datasetId}/anomalies`}>
                  <Button variant="secondary" size="sm">Detect anomalies</Button>
                </Link>
                <Link href={`/datasets/${datasetId}/drift`}>
                  <Button variant="secondary" size="sm">Compare drift</Button>
                </Link>
                <Link href={`/datasets/${datasetId}/cleaning`}>
                  <Button variant="secondary" size="sm">Review cleaning</Button>
                </Link>
              </div>
            </Card>

            <Card>
              <CardHeader
                title="Dataset preview"
                description={
                  preview
                    ? `Showing page ${preview.page} of ${totalPages} (${preview.total_rows.toLocaleString()} total rows)`
                    : "Loading rows..."
                }
                action={
                  <div className="flex items-center gap-2">
                    <Button
                      variant="secondary"
                      size="sm"
                      disabled={page <= 1}
                      onClick={() => setPage((p) => Math.max(1, p - 1))}
                    >
                      <ChevronLeft className="h-4 w-4" strokeWidth={1.5} />
                      Prev
                    </Button>
                    <Button
                      variant="secondary"
                      size="sm"
                      disabled={page >= totalPages}
                      onClick={() => setPage((p) => p + 1)}
                    >
                      Next
                      <ChevronRight className="h-4 w-4" strokeWidth={1.5} />
                    </Button>
                  </div>
                }
              />
              {preview && (
                <div className="overflow-x-auto">
                  <table className="w-full text-left text-xs">
                    <thead>
                      <tr className="border-b border-slate-200/10 text-slate-400">
                        <th className="py-2 pr-3 font-mono font-medium">#</th>
                        {preview.columns.map((col) => (
                          <th key={col} className="py-2 pr-4 font-medium whitespace-nowrap">
                            {col}
                          </th>
                        ))}
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-200/10">
                      {preview.rows.map((row, idx) => (
                        <tr key={idx} className="hover:bg-[#111c33]/60">
                          <td className="py-2 pr-3 font-mono tabular-nums text-slate-500">
                            {(page - 1) * preview.page_size + idx + 1}
                          </td>
                          {preview.columns.map((col) => {
                            const val = row[col];
                            return (
                              <td
                                key={col}
                                className="max-w-[220px] truncate py-2 pr-4 font-mono text-slate-200"
                              >
                                {val === null || val === undefined ? (
                                  <span className="text-slate-600">null</span>
                                ) : (
                                  String(val)
                                )}
                              </td>
                            );
                          })}
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </Card>
          </>
        )}
      </div>
    </AppShell>
  );
}
