"use client";

import React, { useEffect, useState } from "react";
import { useParams } from "next/navigation";
import { AppShell } from "@/components/layout/AppShell";
import { Card, CardHeader } from "@/components/ui/Card";
import { Badge } from "@/components/ui/Badge";
import { Alert } from "@/components/ui/Alert";
import { api, ApiError } from "@/lib/api";
import type { DatasetDetail, QualityReport } from "@/lib/types";

interface ProfileCol {
  name: string;
  inferred_type: string;
  semantic_type: string;
  missing_count: number;
  missing_percentage: number;
  unique_count: number;
  unique_percentage: number;
  sample_values: string[];
  statistics: Record<string, unknown>;
}

export default function ProfilingPage() {
  const { id } = useParams<{ id: string }>();
  const [dataset, setDataset] = useState<DatasetDetail | null>(null);
  const [report, setReport] = useState<QualityReport | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let active = true;
    Promise.all([api.getDataset(id), api.getProfiling(id)])
      .then(([ds, prof]) => {
        if (!active) return;
        setDataset(ds);
        setReport(prof);
      })
      .catch((err) => {
        if (active) setError(err instanceof ApiError ? err.message : "Failed to load profile.");
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [id]);

  const columns = ((report?.details?.columns as ProfileCol[]) || []);
  const outliers = ((report?.details?.statistical_outliers as Array<Record<string, unknown>>) || []);

  return (
    <AppShell datasetId={id} datasetName={dataset?.name}>
      <div className="space-y-6">
        <div>
          <h1 className="text-2xl font-semibold text-slate-100">Automated data profiling</h1>
          <p className="mt-1 text-sm text-slate-400">
            Structural types, missingness rates, cardinality, distributions, and statistical outliers
          </p>
        </div>

        {error && <Alert tone="error">{error}</Alert>}

        {loading ? (
          <Card><p className="py-8 text-center text-sm text-slate-400">Loading profiling report...</p></Card>
        ) : report ? (
          <>
            <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
              <Card>
                <p className="text-xs text-slate-400">Rows profiled</p>
                <p className="mt-1.5 text-xl font-semibold tabular-nums">
                  {Number(report.summary.row_count || 0).toLocaleString()}
                </p>
              </Card>
              <Card>
                <p className="text-xs text-slate-400">Missing cells</p>
                <p className="mt-1.5 text-xl font-semibold tabular-nums">
                  {Number(report.summary.missing_cells || 0).toLocaleString()}{" "}
                  <span className="text-xs font-normal text-slate-400">
                    ({String(report.summary.missing_percentage ?? 0)}%)
                  </span>
                </p>
              </Card>
              <Card>
                <p className="text-xs text-slate-400">Exact duplicate rows</p>
                <p className="mt-1.5 text-xl font-semibold tabular-nums">
                  {Number(report.summary.exact_duplicate_rows || 0).toLocaleString()}
                </p>
              </Card>
              <Card>
                <p className="text-xs text-slate-400">Columns with IQR outliers</p>
                <p className="mt-1.5 text-xl font-semibold tabular-nums">
                  {String(report.summary.columns_with_outliers ?? 0)}
                </p>
              </Card>
            </div>

            <Card>
              <CardHeader
                title="Column profile matrix"
                description="Observed schema, semantic type inference, missingness, and summary stats"
              />
              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead>
                    <tr className="border-b border-slate-200/10 text-slate-400">
                      <th className="pb-2.5 pr-4 font-medium">Column</th>
                      <th className="pb-2.5 pr-4 font-medium">Type</th>
                      <th className="pb-2.5 pr-4 font-medium text-right">Missing</th>
                      <th className="pb-2.5 pr-4 font-medium text-right">Unique</th>
                      <th className="pb-2.5 pr-4 font-medium">Distribution / range</th>
                      <th className="pb-2.5 font-medium">Samples</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-200/10">
                    {columns.map((c) => {
                      const stats = c.statistics || {};
                      const statText =
                        stats.min !== undefined
                          ? `min ${stats.min}, median ${stats.median}, max ${stats.max}`
                          : stats.min_date
                          ? `${String(stats.min_date).slice(0, 10)} to ${String(stats.max_date).slice(0, 10)}`
                          : stats.invalid_format_count !== undefined
                          ? `${stats.invalid_format_count} invalid format`
                          : `len ${stats.min_length ?? 0}–${stats.max_length ?? 0}`;
                      return (
                        <tr key={c.name} className="hover:bg-[#111c33]/60">
                          <td className="py-2.5 pr-4 font-medium text-slate-100">{c.name}</td>
                          <td className="py-2.5 pr-4">
                            <Badge tone="info">{c.semantic_type}</Badge>
                          </td>
                          <td className="py-2.5 pr-4 text-right font-mono tabular-nums text-slate-300">
                            {c.missing_count} ({c.missing_percentage}%)
                          </td>
                          <td className="py-2.5 pr-4 text-right font-mono tabular-nums text-slate-300">
                            {c.unique_count} ({c.unique_percentage}%)
                          </td>
                          <td className="py-2.5 pr-4 font-mono tabular-nums text-slate-300">
                            {statText}
                          </td>
                          <td className="max-w-[200px] truncate py-2.5 font-mono text-slate-400">
                            {c.sample_values.join(", ") || "—"}
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            </Card>

            {outliers.length > 0 && (
              <Card>
                <CardHeader
                  title="Statistical IQR outliers"
                  description="Values outside 1.5×IQR fences; inspect domain context before treating as errors"
                />
                <div className="space-y-2.5">
                  {outliers.map((o) => (
                    <div
                      key={String(o.column)}
                      className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-slate-200/10 bg-[#111c33]/60 px-4 py-2.5 text-xs"
                    >
                      <div>
                        <span className="font-medium text-slate-100">{String(o.column)}</span>
                        <span className="ml-2 text-slate-400">
                          Fences [{String(o.lower_fence)}, {String(o.upper_fence)}]
                        </span>
                      </div>
                      <Badge tone="warning">{String(o.outlier_count)} candidate outlier(s)</Badge>
                    </div>
                  ))}
                </div>
              </Card>
            )}
          </>
        ) : null}
      </div>
    </AppShell>
  );
}
