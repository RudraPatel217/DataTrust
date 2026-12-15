"use client";

import React, { useCallback, useEffect, useState } from "react";
import { useParams } from "next/navigation";
import { CopyCheck } from "lucide-react";
import { AppShell } from "@/components/layout/AppShell";
import { Card, CardHeader } from "@/components/ui/Card";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { Alert } from "@/components/ui/Alert";
import { EmptyState } from "@/components/ui/EmptyState";
import { api, ApiError } from "@/lib/api";
import type { DatasetDetail, QualityReport } from "@/lib/types";

export default function DuplicatesPage() {
  const { id } = useParams<{ id: string }>();
  const [dataset, setDataset] = useState<DatasetDetail | null>(null);
  const [report, setReport] = useState<QualityReport | null>(null);
  const [selectedCols, setSelectedCols] = useState<string[]>([]);
  const [trimWhitespace, setTrimWhitespace] = useState(true);
  const [caseInsensitive, setCaseInsensitive] = useState(true);
  const [stripPunctuation, setStripPunctuation] = useState(false);
  const [enableFuzzy, setEnableFuzzy] = useState(false);
  const [fuzzyThreshold, setFuzzyThreshold] = useState(0.88);
  const [running, setRunning] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const loadData = useCallback(async () => {
    try {
      const ds = await api.getDataset(id);
      setDataset(ds);
      try {
        const rep = await api.getDuplicateReport(id);
        setReport(rep);
      } catch {
        setReport(null);
      }
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to load dataset.");
    }
  }, [id]);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  const toggleCol = (col: string) => {
    setSelectedCols((prev) =>
      prev.includes(col) ? prev.filter((c) => c !== col) : [...prev, col]
    );
  };

  const handleRun = async () => {
    setError(null);
    setRunning(true);
    try {
      await api.runDuplicateDetection(id, {
        columns: selectedCols.length > 0 ? selectedCols : null,
        trim_whitespace: trimWhitespace,
        case_insensitive: caseInsensitive,
        strip_punctuation: stripPunctuation,
        enable_fuzzy: enableFuzzy,
        fuzzy_threshold: fuzzyThreshold,
      });
      await loadData();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Duplicate detection failed.");
    } finally {
      setRunning(false);
    }
  };

  const columns = dataset?.latest_version?.columns_schema || [];
  const groups = (report?.details?.groups as Array<Record<string, unknown>>) || [];
  const fuzzyPairs = (report?.details?.fuzzy_pairs as Array<Record<string, unknown>>) || [];

  return (
    <AppShell datasetId={id} datasetName={dataset?.name}>
      <div className="space-y-6">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div>
            <h1 className="text-2xl font-semibold text-slate-100">Duplicate detection</h1>
            <p className="mt-1 text-sm text-slate-400">
              Detect exact, normalized, and fuzzy duplicate records for review without automatic merging
            </p>
          </div>
          <Button onClick={handleRun} loading={running}>
            Run duplicate scan
          </Button>
        </div>

        {error && <Alert tone="error">{error}</Alert>}

        <Card>
          <CardHeader
            title="Matching configuration"
            description="Leave all columns unselected to evaluate across the entire record"
          />
          <div className="space-y-4">
            <div className="flex flex-wrap gap-2">
              {columns.map((c) => {
                const active = selectedCols.includes(c.name);
                return (
                  <button
                    key={c.name}
                    type="button"
                    onClick={() => toggleCol(c.name)}
                    className={`rounded-md border px-2.5 py-1 text-xs transition-colors ${
                      active
                        ? "border-blue-500/40 bg-blue-600/20 text-blue-200"
                        : "border-slate-200/10 bg-[#111c33] text-slate-300 hover:border-slate-200/25"
                    }`}
                  >
                    {c.name}
                  </button>
                );
              })}
            </div>

            <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
              <label className="flex items-center gap-2 text-xs text-slate-300">
                <input
                  type="checkbox"
                  checked={trimWhitespace}
                  onChange={(e) => setTrimWhitespace(e.target.checked)}
                />
                Trim whitespace
              </label>
              <label className="flex items-center gap-2 text-xs text-slate-300">
                <input
                  type="checkbox"
                  checked={caseInsensitive}
                  onChange={(e) => setCaseInsensitive(e.target.checked)}
                />
                Case-insensitive matching
              </label>
              <label className="flex items-center gap-2 text-xs text-slate-300">
                <input
                  type="checkbox"
                  checked={stripPunctuation}
                  onChange={(e) => setStripPunctuation(e.target.checked)}
                />
                Strip punctuation
              </label>
              <label className="flex items-center gap-2 text-xs text-slate-300">
                <input
                  type="checkbox"
                  checked={enableFuzzy}
                  onChange={(e) => setEnableFuzzy(e.target.checked)}
                />
                Enable fuzzy similarity
              </label>
            </div>

            {enableFuzzy && (
              <div className="max-w-xs space-y-1">
                <div className="flex justify-between text-xs text-slate-300">
                  <span>Fuzzy similarity threshold</span>
                  <span className="font-mono tabular-nums">{Math.round(fuzzyThreshold * 100)}%</span>
                </div>
                <input
                  type="range"
                  min={0.6}
                  max={0.99}
                  step={0.01}
                  value={fuzzyThreshold}
                  onChange={(e) => setFuzzyThreshold(Number(e.target.value))}
                  className="w-full"
                />
              </div>
            )}
          </div>
        </Card>

        {!report ? (
          <EmptyState
            icon={<CopyCheck className="h-5 w-5" strokeWidth={1.5} />}
            title="No duplicate scan run yet"
            description="Configure key columns or normalization rules above and run a scan to inspect candidate duplicate groups."
          />
        ) : (
          <>
            <Alert tone="info">{String(report.summary.note || "")}</Alert>
            <div className="grid gap-4 sm:grid-cols-3">
              <Card>
                <p className="text-xs text-slate-400">Exact duplicate rows</p>
                <p className="mt-1.5 text-xl font-semibold tabular-nums">
                  {String(report.summary.exact_duplicate_extra_rows ?? 0)}
                </p>
              </Card>
              <Card>
                <p className="text-xs text-slate-400">Normalized duplicate groups</p>
                <p className="mt-1.5 text-xl font-semibold tabular-nums">
                  {String(report.summary.normalized_duplicate_groups ?? 0)}
                </p>
              </Card>
              <Card>
                <p className="text-xs text-slate-400">Fuzzy candidate pairs</p>
                <p className="mt-1.5 text-xl font-semibold tabular-nums">
                  {String(report.summary.fuzzy_candidate_pairs ?? 0)}
                </p>
              </Card>
            </div>

            <Card>
              <CardHeader title="Detected duplicate clusters" />
              {groups.length === 0 && fuzzyPairs.length === 0 ? (
                <p className="text-xs text-slate-400">No duplicate clusters detected under current settings.</p>
              ) : (
                <div className="space-y-3">
                  {groups.map((g, idx) => (
                    <div
                      key={idx}
                      className="rounded-lg border border-slate-200/10 bg-[#111c33]/60 p-3.5 text-xs"
                    >
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <Badge tone="warning">{String(g.matching_reason)}</Badge>
                        <span className="font-mono tabular-nums text-slate-300">
                          {String(g.record_count)} records · confidence {String(g.confidence)}
                        </span>
                      </div>
                      <p className="mt-2 font-mono text-slate-300">
                        Rows: {((g.row_indices as number[]) || []).map((r) => r + 1).join(", ")}
                      </p>
                      <p className="mt-1 text-slate-400">
                        Key values: {((g.sample_key as string[]) || []).join(" | ")}
                      </p>
                    </div>
                  ))}
                  {fuzzyPairs.map((fp, idx) => (
                    <div
                      key={`f-${idx}`}
                      className="rounded-lg border border-slate-200/10 bg-[#111c33]/60 p-3.5 text-xs"
                    >
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <Badge tone="info">{String(fp.matching_reason)}</Badge>
                        <span className="font-mono tabular-nums text-slate-300">
                          Confidence {String(fp.confidence)}
                        </span>
                      </div>
                      <p className="mt-2 font-mono text-slate-300">
                        Row {Number(fp.row_index_a) + 1}: {String(fp.value_a)}
                      </p>
                      <p className="mt-1 font-mono text-slate-400">
                        Row {Number(fp.row_index_b) + 1}: {String(fp.value_b)}
                      </p>
                    </div>
                  ))}
                </div>
              )}
            </Card>
          </>
        )}
      </div>
    </AppShell>
  );
}
