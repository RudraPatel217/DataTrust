"use client";

import React, { useCallback, useEffect, useState } from "react";
import { useParams } from "next/navigation";
import { Radar } from "lucide-react";
import { AppShell } from "@/components/layout/AppShell";
import { Card, CardHeader } from "@/components/ui/Card";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { Alert } from "@/components/ui/Alert";
import { EmptyState } from "@/components/ui/EmptyState";
import { api, ApiError } from "@/lib/api";
import type { DatasetDetail, QualityReport } from "@/lib/types";

export default function AnomaliesPage() {
  const { id } = useParams<{ id: string }>();
  const [dataset, setDataset] = useState<DatasetDetail | null>(null);
  const [report, setReport] = useState<QualityReport | null>(null);
  const [selectedCols, setSelectedCols] = useState<string[]>([]);
  const [contamination, setContamination] = useState(0.05);
  const [running, setRunning] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const loadData = useCallback(async () => {
    try {
      const ds = await api.getDataset(id);
      setDataset(ds);
      const numericCols = (ds.latest_version?.columns_schema || [])
        .filter((c) => c.dtype === "integer" || c.dtype === "float")
        .map((c) => c.name);
      setSelectedCols((prev) => (prev.length > 0 ? prev : numericCols));
      try {
        const rep = await api.getAnomalyReport(id);
        setReport(rep);
      } catch {
        setReport(null);
      }
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to load anomaly data.");
    }
  }, [id]);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  const numericColumns = (dataset?.latest_version?.columns_schema || []).filter(
    (c) => c.dtype === "integer" || c.dtype === "float"
  );

  const toggleCol = (col: string) => {
    setSelectedCols((prev) =>
      prev.includes(col) ? prev.filter((c) => c !== col) : [...prev, col]
    );
  };

  const handleRun = async () => {
    if (selectedCols.length === 0) {
      setError("Select at least one numerical column for Isolation Forest.");
      return;
    }
    setError(null);
    setRunning(true);
    try {
      await api.runAnomalyDetection(id, {
        columns: selectedCols,
        contamination,
      });
      await loadData();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Anomaly detection failed.");
    } finally {
      setRunning(false);
    }
  };

  const flagged = (report?.details?.flagged_records as Array<Record<string, unknown>>) || [];

  return (
    <AppShell datasetId={id} datasetName={dataset?.name}>
      <div className="space-y-6">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div>
            <h1 className="text-2xl font-semibold text-slate-100">Anomaly detection</h1>
            <p className="mt-1 text-sm text-slate-400">
              Scikit-learn Isolation Forest with median imputation and z-score feature attribution
            </p>
          </div>
          <Button onClick={handleRun} loading={running} disabled={numericColumns.length === 0}>
            Run Isolation Forest
          </Button>
        </div>

        {error && <Alert tone="error">{error}</Alert>}

        <Card>
          <CardHeader
            title="Model & sensitivity configuration"
            description="Only numerical columns are eligible; missing values are imputed explicitly inside the pipeline"
          />
          {numericColumns.length === 0 ? (
            <p className="text-xs text-slate-400">
              No numeric columns were detected in this dataset version.
            </p>
          ) : (
            <div className="space-y-4">
              <div className="flex flex-wrap gap-2">
                {numericColumns.map((c) => {
                  const active = selectedCols.includes(c.name);
                  return (
                    <button
                      key={c.name}
                      type="button"
                      onClick={() => toggleCol(c.name)}
                      className={`rounded-md border px-2.5 py-1 text-xs transition-colors ${
                        active
                          ? "border-blue-500/40 bg-blue-600/20 text-blue-200"
                          : "border-slate-200/10 bg-[#111c33] text-slate-300"
                      }`}
                    >
                      {c.name} ({c.dtype})
                    </button>
                  );
                })}
              </div>

              <div className="max-w-sm space-y-1">
                <div className="flex justify-between text-xs text-slate-300">
                  <span>Contamination sensitivity</span>
                  <span className="font-mono tabular-nums">{(contamination * 100).toFixed(1)}%</span>
                </div>
                <input
                  type="range"
                  min={0.01}
                  max={0.25}
                  step={0.01}
                  value={contamination}
                  onChange={(e) => setContamination(Number(e.target.value))}
                  className="w-full"
                />
              </div>
            </div>
          )}
        </Card>

        {!report ? (
          <EmptyState
            icon={<Radar className="h-5 w-5" strokeWidth={1.5} />}
            title="No anomaly model run yet"
            description="Select numerical columns and sensitivity above to score records and inspect contributing features."
          />
        ) : (
          <>
            <Alert tone="warning">{String(report.summary.caution_note || "")}</Alert>
            <div className="grid gap-4 sm:grid-cols-3">
              <Card>
                <p className="text-xs text-slate-400">Rows evaluated</p>
                <p className="mt-1.5 text-xl font-semibold tabular-nums">
                  {String(report.summary.total_rows_evaluated ?? 0)}
                </p>
              </Card>
              <Card>
                <p className="text-xs text-slate-400">Flagged records</p>
                <p className="mt-1.5 text-xl font-semibold tabular-nums">
                  {String(report.summary.flagged_anomaly_count ?? 0)}
                </p>
              </Card>
              <Card>
                <p className="text-xs text-slate-400">Analysis version</p>
                <p className="mt-1.5 font-mono text-sm text-slate-200">
                  {report.analysis_version}
                </p>
              </Card>
            </div>

            <Card>
              <CardHeader
                title="Flagged records"
                description="Ranked by Isolation Forest decision score (lower decision score = stronger statistical isolation)"
              />
              <div className="space-y-3">
                {flagged.map((rec) => (
                  <div
                    key={String(rec.row_index)}
                    className="rounded-lg border border-slate-200/10 bg-[#111c33]/60 p-3.5 text-xs"
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="flex items-center gap-2">
                        <Badge tone="warning">Row {Number(rec.row_index) + 1}</Badge>
                        <span className="font-mono tabular-nums text-slate-300">
                          Decision score: {String(rec.decision_score)} · Severity rank:{" "}
                          {String(rec.anomaly_severity_percentile)}%
                        </span>
                      </div>
                    </div>
                    <p className="mt-2 text-slate-300">{String(rec.explanation)}</p>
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
