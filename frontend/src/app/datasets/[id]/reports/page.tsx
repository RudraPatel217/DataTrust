"use client";

import React, { useEffect, useState } from "react";
import { useParams } from "next/navigation";
import { FileDown } from "lucide-react";
import { AppShell } from "@/components/layout/AppShell";
import { Card, CardHeader } from "@/components/ui/Card";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { Select } from "@/components/ui/Input";
import { Alert } from "@/components/ui/Alert";
import { api, ApiError } from "@/lib/api";
import type { DatasetDetail, DriftReport, QualityReport } from "@/lib/types";
import { formatDateTime } from "@/lib/validation";

export default function ReportsAndExportPage() {
  const { id } = useParams<{ id: string }>();
  const [dataset, setDataset] = useState<DatasetDetail | null>(null);
  const [versionId, setVersionId] = useState("");
  const [qualityReports, setQualityReports] = useState<QualityReport[]>([]);
  const [driftReports, setDriftReports] = useState<DriftReport[]>([]);
  const [downloading, setDownloading] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const handleDownload = async (url: string, fallbackName: string, key: string) => {
    setError(null);
    setDownloading(key);
    try {
      const res = await fetch(url, { credentials: "include" });
      if (!res.ok) {
        let msg = `Export failed (${res.status})`;
        try {
          const j = await res.json();
          if (typeof j.detail === "string") msg = j.detail;
        } catch {
          // ignore
        }
        throw new Error(msg);
      }
      const blob = await res.blob();
      const objectUrl = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = objectUrl;
      a.download = fallbackName;
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(objectUrl);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Export download failed.");
    } finally {
      setDownloading(null);
    }
  };

  useEffect(() => {
    let active = true;
    Promise.all([api.getDataset(id), api.listAllReports(id)])
      .then(([ds, reps]) => {
        if (!active) return;
        setDataset(ds);
        setVersionId(ds.latest_version?.id || "");
        setQualityReports(reps.quality_reports);
        setDriftReports(reps.drift_reports);
      })
      .catch((err) => {
        if (active) setError(err instanceof ApiError ? err.message : "Failed to load reports.");
      });
    return () => {
      active = false;
    };
  }, [id]);

  return (
    <AppShell datasetId={id} datasetName={dataset?.name}>
      <div className="space-y-6">
        <div>
          <h1 className="text-2xl font-semibold text-slate-100">Reports & safe export</h1>
          <p className="mt-1 text-sm text-slate-400">
            Download validated dataset versions and structured analysis reports with formula-injection neutralization
          </p>
        </div>

        {error && <Alert tone="error">{error}</Alert>}

        <Alert tone="info" title="Spreadsheet formula protection active">
          Every CSV and Excel export automatically escapes cell values beginning with =, +, -, @, tab, or carriage return to prevent spreadsheet formula execution.
        </Alert>

        <Card>
          <CardHeader
            title="Export dataset & report bundle"
            action={
              dataset && (
                <div className="w-56">
                  <Select
                    label="Target version"
                    value={versionId}
                    onChange={(e) => setVersionId(e.target.value)}
                  >
                    {dataset.versions.map((v) => (
                      <option key={v.id} value={v.id}>
                        v{v.version_number} ({v.source_type})
                      </option>
                    ))}
                  </Select>
                </div>
              )
            }
          />
          <div className="flex flex-wrap gap-3">
            <Button
              variant="primary"
              size="sm"
              loading={downloading === "csv"}
              onClick={() =>
                handleDownload(
                  api.getExportDatasetUrl(id, "csv", versionId),
                  `datatrust_${id}.csv`,
                  "csv"
                )
              }
            >
              <FileDown className="h-4 w-4" strokeWidth={1.5} />
              Export dataset (CSV)
            </Button>
            <Button
              variant="secondary"
              size="sm"
              loading={downloading === "xlsx"}
              onClick={() =>
                handleDownload(
                  api.getExportDatasetUrl(id, "xlsx", versionId),
                  `datatrust_${id}.xlsx`,
                  "xlsx"
                )
              }
            >
              <FileDown className="h-4 w-4" strokeWidth={1.5} />
              Export dataset (XLSX)
            </Button>
            <Button
              variant="secondary"
              size="sm"
              loading={downloading === "rep-xlsx"}
              onClick={() =>
                handleDownload(
                  api.getExportReportUrl(id, "xlsx", versionId),
                  `datatrust_report_${id}.xlsx`,
                  "rep-xlsx"
                )
              }
            >
              <FileDown className="h-4 w-4" strokeWidth={1.5} />
              Export reports (XLSX)
            </Button>
            <Button
              variant="secondary"
              size="sm"
              loading={downloading === "rep-json"}
              onClick={() =>
                handleDownload(
                  api.getExportReportUrl(id, "json", versionId),
                  `datatrust_report_${id}.json`,
                  "rep-json"
                )
              }
            >
              <FileDown className="h-4 w-4" strokeWidth={1.5} />
              Export reports (JSON)
            </Button>
          </div>
        </Card>

        <Card>
          <CardHeader title="Generated analysis reports" />
          {qualityReports.length === 0 && driftReports.length === 0 ? (
            <p className="text-xs text-slate-400">No reports recorded yet.</p>
          ) : (
            <div className="space-y-2.5">
              {qualityReports.map((r) => (
                <div
                  key={r.id}
                  className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-slate-200/10 bg-[#111c33]/60 px-4 py-2.5 text-xs"
                >
                  <div className="flex items-center gap-2.5">
                    <Badge tone="info">{r.report_type}</Badge>
                    <span className="font-mono text-slate-300">v{r.analysis_version}</span>
                    {r.overall_score !== null && (
                      <span className="font-mono tabular-nums text-blue-300">
                        Score: {r.overall_score}/100
                      </span>
                    )}
                  </div>
                  <span className="tabular-nums text-slate-400">
                    {formatDateTime(r.created_at)}
                  </span>
                </div>
              ))}
              {driftReports.map((d) => (
                <div
                  key={d.id}
                  className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-slate-200/10 bg-[#111c33]/60 px-4 py-2.5 text-xs"
                >
                  <div className="flex items-center gap-2.5">
                    <Badge tone={d.overall_drift_detected ? "warning" : "success"}>drift</Badge>
                    <span className="text-slate-300">
                      {d.drifted_column_count} drifted column(s)
                    </span>
                  </div>
                  <span className="tabular-nums text-slate-400">
                    {formatDateTime(d.created_at)}
                  </span>
                </div>
              ))}
            </div>
          )}
        </Card>
      </div>
    </AppShell>
  );
}
