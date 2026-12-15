"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { Database, Plus, ArrowRight, FileSpreadsheet } from "lucide-react";
import { AppShell } from "@/components/layout/AppShell";
import { Card } from "@/components/ui/Card";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { EmptyState } from "@/components/ui/EmptyState";
import { Alert } from "@/components/ui/Alert";
import { api, ApiError } from "@/lib/api";
import type { DatasetSummary } from "@/lib/types";
import { formatBytes, formatDateTime } from "@/lib/validation";

export default function DashboardPage() {
  const [datasets, setDatasets] = useState<DatasetSummary[]>([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    api
      .listDatasets(1, 50)
      .then((res) => {
        if (!active) return;
        setDatasets(res.items);
        setTotal(res.total);
      })
      .catch((err) => {
        if (!active) return;
        setError(err instanceof ApiError ? err.message : "Failed to load datasets.");
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, []);

  const totalRows = datasets.reduce(
    (acc, ds) => acc + (ds.latest_version?.row_count || 0),
    0
  );
  const totalBytes = datasets.reduce(
    (acc, ds) => acc + (ds.latest_version?.file_size_bytes || 0),
    0
  );

  return (
    <AppShell>
      <div className="space-y-6">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div>
            <h1 className="text-2xl font-semibold text-slate-100">Dataset workspace</h1>
            <p className="mt-1 text-sm text-slate-400">
              Manage uploaded datasets, inspect automated profiles, and track quality analyses
            </p>
          </div>
          <Link href="/datasets/upload">
            <Button>
              <Plus className="h-4 w-4" strokeWidth={1.5} />
              Upload dataset
            </Button>
          </Link>
        </div>

        {error && <Alert tone="error">{error}</Alert>}

        <div className="grid gap-4 sm:grid-cols-3">
          <Card>
            <p className="text-xs text-slate-400">Active datasets</p>
            <p className="mt-2 text-2xl font-semibold tabular-nums text-slate-100">
              {loading ? "—" : total}
            </p>
          </Card>
          <Card>
            <p className="text-xs text-slate-400">Indexed rows (latest versions)</p>
            <p className="mt-2 text-2xl font-semibold tabular-nums text-slate-100">
              {loading ? "—" : totalRows.toLocaleString()}
            </p>
          </Card>
          <Card>
            <p className="text-xs text-slate-400">Private storage footprint</p>
            <p className="mt-2 text-2xl font-semibold tabular-nums text-slate-100">
              {loading ? "—" : formatBytes(totalBytes)}
            </p>
          </Card>
        </div>

        <Card>
          <div className="mb-4 flex items-center justify-between">
            <h2 className="text-base font-medium text-slate-100">Datasets</h2>
            <span className="font-mono text-xs text-slate-400 tabular-nums">
              {total} total
            </span>
          </div>

          {loading ? (
            <div className="py-12 text-center text-sm text-slate-400">
              Loading datasets...
            </div>
          ) : datasets.length === 0 ? (
            <EmptyState
              icon={<Database className="h-5 w-5" strokeWidth={1.5} />}
              title="No datasets uploaded yet"
              description="Upload a CSV or Excel (.xlsx) workbook to automatically profile columns, validate rules, detect anomalies, and monitor drift."
              action={
                <Link href="/datasets/upload">
                  <Button>Upload your first dataset</Button>
                </Link>
              }
            />
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-sm">
                <thead>
                  <tr className="border-b border-slate-200/10 text-xs text-slate-400">
                    <th className="pb-3 font-medium">Dataset</th>
                    <th className="pb-3 font-medium">Format</th>
                    <th className="pb-3 font-medium text-right">Version</th>
                    <th className="pb-3 font-medium text-right">Rows</th>
                    <th className="pb-3 font-medium text-right">Columns</th>
                    <th className="pb-3 font-medium">Uploaded</th>
                    <th className="pb-3 text-right font-medium">Open</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-200/10">
                  {datasets.map((ds) => (
                    <tr
                      key={ds.id}
                      className="transition-colors hover:bg-[#111c33]/60"
                    >
                      <td className="py-3 pr-4">
                        <div className="flex items-center gap-2.5">
                          <FileSpreadsheet
                            className="h-4 w-4 shrink-0 text-slate-400"
                            strokeWidth={1.5}
                          />
                          <div>
                            <Link
                              href={`/datasets/${ds.id}`}
                              className="font-medium text-slate-100 hover:text-blue-300"
                            >
                              {ds.name}
                            </Link>
                            <p className="text-xs text-slate-500">
                              {ds.original_filename}
                            </p>
                          </div>
                        </div>
                      </td>
                      <td className="py-3 pr-4">
                        <Badge tone="info">{ds.file_format.toUpperCase()}</Badge>
                      </td>
                      <td className="py-3 pr-4 text-right font-mono text-xs tabular-nums text-slate-300">
                        v{ds.latest_version?.version_number ?? 1}
                      </td>
                      <td className="py-3 pr-4 text-right font-mono text-xs tabular-nums text-slate-300">
                        {(ds.latest_version?.row_count ?? 0).toLocaleString()}
                      </td>
                      <td className="py-3 pr-4 text-right font-mono text-xs tabular-nums text-slate-300">
                        {ds.latest_version?.column_count ?? 0}
                      </td>
                      <td className="py-3 pr-4 text-xs tabular-nums text-slate-400">
                        {formatDateTime(ds.created_at)}
                      </td>
                      <td className="py-3 text-right">
                        <Link
                          href={`/datasets/${ds.id}`}
                          className="inline-flex items-center gap-1 text-xs font-medium text-blue-400 hover:text-blue-300"
                        >
                          <span>Inspect</span>
                          <ArrowRight className="h-3.5 w-3.5" strokeWidth={1.5} />
                        </Link>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Card>
      </div>
    </AppShell>
  );
}
