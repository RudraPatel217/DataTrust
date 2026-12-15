"use client";

import React, { useCallback, useEffect, useState } from "react";
import { useParams } from "next/navigation";
import { Activity } from "lucide-react";
import { AppShell } from "@/components/layout/AppShell";
import { Card, CardHeader } from "@/components/ui/Card";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { Input, Select } from "@/components/ui/Input";
import { Alert } from "@/components/ui/Alert";
import { EmptyState } from "@/components/ui/EmptyState";
import { api, ApiError } from "@/lib/api";
import type { DatasetDetail, DatasetSummary, DriftReport } from "@/lib/types";
import { formatDateTime } from "@/lib/validation";

export default function DriftMonitoringPage() {
  const { id } = useParams<{ id: string }>();
  const [dataset, setDataset] = useState<DatasetDetail | null>(null);
  const [allDatasets, setAllDatasets] = useState<DatasetSummary[]>([]);
  const [reports, setReports] = useState<DriftReport[]>([]);
  const [referenceId, setReferenceId] = useState("");
  const [psiThreshold, setPsiThreshold] = useState("0.2");
  const [ksAlpha, setKsAlpha] = useState("0.05");
  const [missingThreshold, setMissingThreshold] = useState("0.05");
  const [jsThreshold, setJsThreshold] = useState("0.15");
  const [running, setRunning] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const loadData = useCallback(async () => {
    try {
      const [ds, list, hist] = await Promise.all([
        api.getDataset(id),
        api.listDatasets(1, 100),
        api.listDriftReports(id),
      ]);
      setDataset(ds);
      const candidates = list.items.filter((d) => d.id !== id);
      setAllDatasets(candidates);
      setReferenceId((prev) => prev || candidates[0]?.id || "");
      setReports(hist);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to load drift data.");
    }
  }, [id]);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  const handleCompare = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!referenceId) {
      setError("Select a valid reference dataset to compare against.");
      return;
    }
    setError(null);
    setRunning(true);
    try {
      await api.compareDrift(id, {
        reference_dataset_id: referenceId,
        psi_threshold: Number(psiThreshold),
        ks_alpha: Number(ksAlpha),
        missing_delta_threshold: Number(missingThreshold),
        categorical_js_threshold: Number(jsThreshold),
      });
      await loadData();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Drift comparison failed.");
    } finally {
      setRunning(false);
    }
  };

  const latest = reports[0] || null;

  return (
    <AppShell datasetId={id} datasetName={dataset?.name}>
      <div className="space-y-6">
        <div>
          <h1 className="text-2xl font-semibold text-slate-100">Data drift monitoring</h1>
          <p className="mt-1 text-sm text-slate-400">
            Compare this dataset against a verified baseline reference using KS, PSI, Wasserstein, and Jensen-Shannon tests
          </p>
        </div>

        {error && <Alert tone="error">{error}</Alert>}

        <Card>
          <CardHeader title="Reference comparison settings" />
          {allDatasets.length === 0 ? (
            <Alert tone="info">
              Upload at least one additional baseline dataset before running drift detection.
              DataTrust never claims drift without a valid reference dataset.
            </Alert>
          ) : (
            <form onSubmit={handleCompare} className="space-y-4">
              <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-5">
                <div className="sm:col-span-2 lg:col-span-1">
                  <Select
                    label="Reference dataset"
                    value={referenceId}
                    onChange={(e) => setReferenceId(e.target.value)}
                  >
                    {allDatasets.map((d) => (
                      <option key={d.id} value={d.id}>
                        {d.name}
                      </option>
                    ))}
                  </Select>
                </div>
                <Input
                  label="PSI threshold"
                  type="number"
                  step="0.05"
                  value={psiThreshold}
                  onChange={(e) => setPsiThreshold(e.target.value)}
                />
                <Input
                  label="KS alpha"
                  type="number"
                  step="0.01"
                  value={ksAlpha}
                  onChange={(e) => setKsAlpha(e.target.value)}
                />
                <Input
                  label="Missing delta"
                  type="number"
                  step="0.01"
                  value={missingThreshold}
                  onChange={(e) => setMissingThreshold(e.target.value)}
                />
                <Input
                  label="JS threshold"
                  type="number"
                  step="0.05"
                  value={jsThreshold}
                  onChange={(e) => setJsThreshold(e.target.value)}
                />
              </div>
              <Button type="submit" loading={running}>
                Run drift comparison
              </Button>
            </form>
          )}
        </Card>

        {!latest ? (
          <EmptyState
            icon={<Activity className="h-5 w-5" strokeWidth={1.5} />}
            title="No drift reports generated yet"
            description="Select a valid reference dataset above to quantify distribution and missing-rate shifts across shared columns."
          />
        ) : (
          <>
            <div className="grid gap-4 sm:grid-cols-3">
              <Card>
                <p className="text-xs text-slate-400">Drift status</p>
                <div className="mt-2">
                  <Badge tone={latest.overall_drift_detected ? "warning" : "success"}>
                    {latest.overall_drift_detected ? "Drift detected" : "Stable vs reference"}
                  </Badge>
                </div>
              </Card>
              <Card>
                <p className="text-xs text-slate-400">Drifted columns</p>
                <p className="mt-1.5 text-xl font-semibold tabular-nums">
                  {latest.drifted_column_count} / {String(latest.summary.columns_compared ?? 0)}
                </p>
              </Card>
              <Card>
                <p className="text-xs text-slate-400">Latest check</p>
                <p className="mt-1.5 text-sm font-medium tabular-nums text-slate-200">
                  {formatDateTime(latest.created_at)}
                </p>
              </Card>
            </div>

            <Card>
              <CardHeader title="Per-column drift telemetry" />
              <div className="space-y-3">
                {latest.column_results.map((col) => (
                  <div
                    key={col.column}
                    className="rounded-lg border border-slate-200/10 bg-[#111c33]/60 p-3.5 text-xs"
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="flex items-center gap-2">
                        <span className="text-sm font-medium text-slate-100">{col.column}</span>
                        <Badge tone="info">{col.column_type}</Badge>
                      </div>
                      <Badge tone={col.drift_detected ? "warning" : "success"}>
                        {col.drift_detected ? "Shifted" : "Within threshold"}
                      </Badge>
                    </div>
                    <p className="mt-2 text-slate-300">{col.explanation}</p>
                    <p className="mt-1 font-mono tabular-nums text-slate-400">
                      Missing rate: {(col.ref_missing_rate * 100).toFixed(1)}% →{" "}
                      {(col.target_missing_rate * 100).toFixed(1)}% (Δ{" "}
                      {(col.missing_rate_delta * 100).toFixed(1)}%)
                    </p>
                  </div>
                ))}
              </div>
            </Card>
          </>
        )}
      </div>
    </AppShell>
  );
}
