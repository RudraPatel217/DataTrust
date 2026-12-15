"use client";

import React, { useCallback, useEffect, useState } from "react";
import { useParams, useRouter } from "next/navigation";
import { Check, Sparkles, X } from "lucide-react";
import { AppShell } from "@/components/layout/AppShell";
import { Card, CardHeader } from "@/components/ui/Card";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { Alert } from "@/components/ui/Alert";
import { EmptyState } from "@/components/ui/EmptyState";
import { api, ApiError } from "@/lib/api";
import type { CleaningSuggestion, DatasetDetail } from "@/lib/types";

export default function CleaningReviewPage() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  const [dataset, setDataset] = useState<DatasetDetail | null>(null);
  const [suggestions, setSuggestions] = useState<CleaningSuggestion[]>([]);
  const [generating, setGenerating] = useState(false);
  const [applying, setApplying] = useState(false);
  const [successMsg, setSuccessMsg] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const loadData = useCallback(async () => {
    try {
      const [ds, sugs] = await Promise.all([
        api.getDataset(id),
        api.listCleaningSuggestions(id),
      ]);
      setDataset(ds);
      setSuggestions(sugs);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to load cleaning suggestions.");
    }
  }, [id]);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  const handleGenerate = async () => {
    setError(null);
    setSuccessMsg(null);
    setGenerating(true);
    try {
      const generated = await api.generateRecommendations(id);
      setSuggestions(generated);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to generate recommendations.");
    } finally {
      setGenerating(false);
    }
  };

  const handleReview = async (sugId: string, decision: "approved" | "rejected") => {
    setError(null);
    try {
      await api.reviewCleaningSuggestion(id, sugId, decision);
      await loadData();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to record review decision.");
    }
  };

  const handleApply = async () => {
    setError(null);
    setApplying(true);
    try {
      const newVersion = await api.applyCleaning(id);
      setSuccessMsg(
        `Created cleaned dataset version v${newVersion.version_number} (${newVersion.row_count} rows). Original raw data remains unchanged.`
      );
      await loadData();
      router.refresh();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to apply cleaning.");
    } finally {
      setApplying(false);
    }
  };

  const approvedExecutableCount = suggestions.filter(
    (s) => s.status === "approved" && s.action_type !== "flag_for_review"
  ).length;

  return (
    <AppShell datasetId={id} datasetName={dataset?.name}>
      <div className="space-y-6">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div>
            <h1 className="text-2xl font-semibold text-slate-100">
              Recommendations & cleaning review
            </h1>
            <p className="mt-1 text-sm text-slate-400">
              Original uploaded data is never modified; approved actions create a new dataset version
            </p>
          </div>
          <div className="flex flex-wrap gap-2">
            <Button variant="secondary" onClick={handleGenerate} loading={generating}>
              Generate recommendations
            </Button>
            <Button
              onClick={handleApply}
              loading={applying}
              disabled={approvedExecutableCount === 0}
            >
              Apply {approvedExecutableCount} approved to new version
            </Button>
          </div>
        </div>

        {error && <Alert tone="error">{error}</Alert>}
        {successMsg && <Alert tone="success">{successMsg}</Alert>}

        {suggestions.length === 0 ? (
          <EmptyState
            icon={<Sparkles className="h-5 w-5" strokeWidth={1.5} />}
            title="No cleaning recommendations generated"
            description="Analyze the latest version to receive defensible normalization, deduplication, and imputation suggestions with cell diffs."
            action={<Button onClick={handleGenerate} loading={generating}>Generate recommendations</Button>}
          />
        ) : (
          <div className="space-y-4">
            {suggestions.map((s) => (
              <Card key={s.id}>
                <CardHeader
                  title={`${s.action_type}${s.column_name ? ` — ${s.column_name}` : ""}`}
                  description={s.rationale}
                  action={
                    <div className="flex items-center gap-2">
                      <Badge
                        tone={
                          s.status === "approved" || s.status === "applied"
                            ? "success"
                            : s.status === "rejected"
                            ? "error"
                            : "info"
                        }
                      >
                        {s.status}
                      </Badge>
                      {s.status !== "applied" && s.action_type !== "flag_for_review" && (
                        <>
                          <Button
                            size="sm"
                            variant={s.status === "approved" ? "primary" : "secondary"}
                            onClick={() => handleReview(s.id, "approved")}
                          >
                            <Check className="h-3.5 w-3.5" strokeWidth={1.5} />
                            Approve
                          </Button>
                          <Button
                            size="sm"
                            variant="ghost"
                            onClick={() => handleReview(s.id, "rejected")}
                          >
                            <X className="h-3.5 w-3.5" strokeWidth={1.5} />
                            Reject
                          </Button>
                        </>
                      )}
                    </div>
                  }
                />
                {s.preview_diff.length > 0 && (
                  <div className="overflow-x-auto rounded-lg border border-slate-200/10 bg-[#070c17] p-3">
                    <table className="w-full text-left font-mono text-xs">
                      <thead>
                        <tr className="text-slate-500">
                          <th className="pb-1.5 pr-4">Row</th>
                          <th className="pb-1.5 pr-4">Before</th>
                          <th className="pb-1.5">After</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-slate-200/10">
                        {s.preview_diff.map((d, idx) => (
                          <tr key={idx}>
                            <td className="py-1.5 pr-4 tabular-nums text-slate-400">
                              {Number(d.row_index) + 1}
                            </td>
                            <td className="py-1.5 pr-4 text-rose-300">
                              {typeof d.before === "object"
                                ? JSON.stringify(d.before)
                                : String(d.before ?? "null")}
                            </td>
                            <td className="py-1.5 text-emerald-300">
                              {String(d.after ?? "null")}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </Card>
            ))}
          </div>
        )}
      </div>
    </AppShell>
  );
}
