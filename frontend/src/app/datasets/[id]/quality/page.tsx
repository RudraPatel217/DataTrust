"use client";

import React, { useCallback, useEffect, useState } from "react";
import { useParams } from "next/navigation";
import { Plus, Trash2, ShieldCheck } from "lucide-react";
import { AppShell } from "@/components/layout/AppShell";
import { Card, CardHeader } from "@/components/ui/Card";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { Input, Select } from "@/components/ui/Input";
import { Alert } from "@/components/ui/Alert";
import { EmptyState } from "@/components/ui/EmptyState";
import { api, ApiError } from "@/lib/api";
import type {
  DatasetDetail,
  DetectedIssue,
  QualityReport,
  ValidationRule,
} from "@/lib/types";

export default function QualityAndValidationPage() {
  const { id } = useParams<{ id: string }>();
  const [dataset, setDataset] = useState<DatasetDetail | null>(null);
  const [report, setReport] = useState<QualityReport | null>(null);
  const [rules, setRules] = useState<ValidationRule[]>([]);
  const [issues, setIssues] = useState<DetectedIssue[]>([]);
  const [running, setRunning] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // Rule builder form
  const [ruleName, setRuleName] = useState("");
  const [ruleType, setRuleType] = useState("not_null");
  const [columnName, setColumnName] = useState("");
  const [severity, setSeverity] = useState<"info" | "warning" | "error">("warning");
  const [minVal, setMinVal] = useState("");
  const [maxVal, setMaxVal] = useState("");
  const [pattern, setPattern] = useState("");
  const [allowedValues, setAllowedValues] = useState("");
  const [rightColumn, setRightColumn] = useState("");
  const [operator, setOperator] = useState("lte");

  const loadAll = useCallback(async () => {
    try {
      const [ds, rls, iss] = await Promise.all([
        api.getDataset(id),
        api.listValidationRules(id),
        api.listIssues(id),
      ]);
      setDataset(ds);
      setRules(rls);
      setIssues(iss.items);
      const firstCol = ds.latest_version?.columns_schema?.[0]?.name || "";
      setColumnName((prev) => prev || firstCol);
      try {
        const q = await api.getQualityReport(id);
        setReport(q);
      } catch {
        setReport(null);
      }
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to load quality data.");
    }
  }, [id]);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  const handleRunQuality = async () => {
    setError(null);
    setRunning(true);
    try {
      await api.runQualityAnalysis(id, { run_async: false });
      await loadAll();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to run quality analysis.");
    } finally {
      setRunning(false);
    }
  };

  const handleCreateRule = async (e: React.FormEvent) => {
    e.preventDefault();
    if (ruleName.trim().length < 2) {
      setError("Rule name must be at least 2 characters.");
      return;
    }
    const config: Record<string, unknown> = {};
    if (ruleType === "range") {
      if (minVal !== "") config.min = Number(minVal);
      if (maxVal !== "") config.max = Number(maxVal);
    } else if (ruleType === "regex") {
      config.pattern = pattern;
    } else if (ruleType === "allowed_values") {
      config.values = allowedValues.split(",").map((s) => s.trim()).filter(Boolean);
    } else if (ruleType === "accuracy_reference") {
      config.verified_values = allowedValues.split(",").map((s) => s.trim()).filter(Boolean);
    } else if (ruleType === "cross_column") {
      config.left_column = columnName;
      config.right_column = rightColumn;
      config.operator = operator;
    }

    setError(null);
    try {
      await api.createValidationRule(id, {
        name: ruleName.trim(),
        rule_type: ruleType,
        column_name: ruleType === "cross_column" ? null : columnName,
        severity,
        config,
      });
      setRuleName("");
      setMinVal("");
      setMaxVal("");
      setPattern("");
      setAllowedValues("");
      await loadAll();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to create rule.");
    }
  };

  const handleDeleteRule = async (ruleId: string) => {
    try {
      await api.deleteValidationRule(id, ruleId);
      await loadAll();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to delete rule.");
    }
  };

  const columns = dataset?.latest_version?.columns_schema || [];
  const dims = (report?.dimension_scores || {}) as Record<string, unknown>;

  return (
    <AppShell datasetId={id} datasetName={dataset?.name}>
      <div className="space-y-6">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div>
            <h1 className="text-2xl font-semibold text-slate-100">
              Data quality & validation rules
            </h1>
            <p className="mt-1 text-sm text-slate-400">
              Configure validation constraints and calculate documented quality scores
            </p>
          </div>
          <Button onClick={handleRunQuality} loading={running}>
            Run validation & quality score
          </Button>
        </div>

        {error && <Alert tone="error">{error}</Alert>}

        {report ? (
          <div className="grid gap-4 lg:grid-cols-12">
            <Card className="lg:col-span-4">
              <p className="text-xs text-slate-400">Overall quality score</p>
              <p className="mt-2 text-4xl font-semibold tabular-nums text-blue-400">
                {report.overall_score ?? "—"}
                <span className="text-base font-normal text-slate-500"> / 100</span>
              </p>
              <p className="mt-3 text-xs leading-relaxed text-slate-400">
                {String(dims.accuracy_note || "")}
              </p>
            </Card>
            <Card className="lg:col-span-8">
              <CardHeader title="Dimension breakdown" />
              <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
                {["completeness", "validity", "uniqueness", "consistency", "accuracy"].map(
                  (dim) => {
                    const val = dims[dim];
                    return (
                      <div
                        key={dim}
                        className="rounded-lg border border-slate-200/10 bg-[#111c33]/70 p-3"
                      >
                        <p className="text-xs capitalize text-slate-400">{dim}</p>
                        <p className="mt-1 text-lg font-semibold tabular-nums text-slate-100">
                          {val === null || val === undefined ? "N/A" : `${val}`}
                        </p>
                      </div>
                    );
                  }
                )}
              </div>
            </Card>
          </div>
        ) : (
          <EmptyState
            icon={<ShieldCheck className="h-5 w-5" strokeWidth={1.5} />}
            title="No quality score computed yet"
            description="Add optional custom rules below and run validation to compute the 0–100 score and review flagged issues."
            action={<Button onClick={handleRunQuality} loading={running}>Run quality check</Button>}
          />
        )}

        <div className="grid gap-6 lg:grid-cols-12">
          <Card className="lg:col-span-5">
            <CardHeader title="Add validation rule" />
            <form onSubmit={handleCreateRule} className="space-y-3.5">
              <Input
                label="Rule name"
                value={ruleName}
                onChange={(e) => setRuleName(e.target.value)}
                placeholder="Valid age bounds"
                required
              />
              <div className="grid gap-3 sm:grid-cols-2">
                <Select
                  label="Rule type"
                  value={ruleType}
                  onChange={(e) => setRuleType(e.target.value)}
                >
                  <option value="not_null">Not null</option>
                  <option value="email">Email format</option>
                  <option value="phone">Phone format</option>
                  <option value="range">Numeric range</option>
                  <option value="date">Date validity</option>
                  <option value="regex">Regex pattern</option>
                  <option value="allowed_values">Allowed values</option>
                  <option value="cross_column">Cross-column check</option>
                  <option value="accuracy_reference">Verified reference values</option>
                </Select>
                <Select
                  label="Severity"
                  value={severity}
                  onChange={(e) => setSeverity(e.target.value as "info" | "warning" | "error")}
                >
                  <option value="error">Error</option>
                  <option value="warning">Warning</option>
                  <option value="info">Info</option>
                </Select>
              </div>
              <Select
                label={ruleType === "cross_column" ? "Left column" : "Target column"}
                value={columnName}
                onChange={(e) => setColumnName(e.target.value)}
              >
                {columns.map((c) => (
                  <option key={c.name} value={c.name}>{c.name}</option>
                ))}
              </Select>

              {ruleType === "range" && (
                <div className="grid gap-3 sm:grid-cols-2">
                  <Input label="Min value" type="number" value={minVal} onChange={(e) => setMinVal(e.target.value)} />
                  <Input label="Max value" type="number" value={maxVal} onChange={(e) => setMaxVal(e.target.value)} />
                </div>
              )}
              {ruleType === "regex" && (
                <Input label="Regex pattern" value={pattern} onChange={(e) => setPattern(e.target.value)} placeholder="^[A-Z]{2}-\d+$" />
              )}
              {(ruleType === "allowed_values" || ruleType === "accuracy_reference") && (
                <Input
                  label="Comma-separated values"
                  value={allowedValues}
                  onChange={(e) => setAllowedValues(e.target.value)}
                  placeholder="US, CA, GB"
                />
              )}
              {ruleType === "cross_column" && (
                <div className="grid gap-3 sm:grid-cols-2">
                  <Select label="Operator" value={operator} onChange={(e) => setOperator(e.target.value)}>
                    <option value="lt">&lt;</option>
                    <option value="lte">&lt;=</option>
                    <option value="eq">==</option>
                    <option value="neq">!=</option>
                    <option value="if_present_then_required">If present, right required</option>
                  </Select>
                  <Select label="Right column" value={rightColumn} onChange={(e) => setRightColumn(e.target.value)}>
                    <option value="">Select column</option>
                    {columns.map((c) => (
                      <option key={c.name} value={c.name}>{c.name}</option>
                    ))}
                  </Select>
                </div>
              )}

              <Button type="submit" size="sm" className="w-full">
                <Plus className="h-3.5 w-3.5" strokeWidth={1.5} />
                Save rule
              </Button>
            </form>
          </Card>

          <Card className="lg:col-span-7">
            <CardHeader
              title="Configured rules"
              description={`${rules.length} rule(s) active on this dataset`}
            />
            {rules.length === 0 ? (
              <p className="text-xs text-slate-400">
                No custom rules configured yet. Automatic schema, missingness, and format checks still run.
              </p>
            ) : (
              <div className="space-y-2">
                {rules.map((r) => (
                  <div
                    key={r.id}
                    className="flex items-center justify-between rounded-lg border border-slate-200/10 bg-[#111c33]/60 px-3.5 py-2.5"
                  >
                    <div className="min-w-0">
                      <div className="flex items-center gap-2">
                        <span className="truncate text-sm font-medium text-slate-100">{r.name}</span>
                        <Badge tone={r.severity === "error" ? "error" : "warning"}>{r.rule_type}</Badge>
                      </div>
                      <p className="text-xs text-slate-400">{r.column_name || "Cross-column"}</p>
                    </div>
                    <button
                      type="button"
                      onClick={() => handleDeleteRule(r.id)}
                      className="rounded-md p-1.5 text-slate-400 hover:bg-rose-500/10 hover:text-rose-300"
                      aria-label={`Delete rule ${r.name}`}
                    >
                      <Trash2 className="h-4 w-4" strokeWidth={1.5} />
                    </button>
                  </div>
                ))}
              </div>
            )}
          </Card>
        </div>

        <Card>
          <CardHeader
            title="Detected issues"
            description="Each issue identifies the exact rule or automatic heuristic responsible"
          />
          {issues.length === 0 ? (
            <p className="text-xs text-slate-400">
              No detected issues recorded for this version yet.
            </p>
          ) : (
            <div className="space-y-2.5">
              {issues.map((iss) => (
                <div
                  key={iss.id}
                  className="rounded-lg border border-slate-200/10 bg-[#111c33]/50 p-3.5 text-xs"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-center gap-2">
                      <Badge tone={iss.severity === "error" ? "error" : iss.severity === "warning" ? "warning" : "info"}>
                        {iss.category}
                      </Badge>
                      <span className="font-medium text-slate-200">{iss.column_name || "Row-level"}</span>
                    </div>
                    <span className="font-mono tabular-nums text-slate-300">
                      {iss.affected_count} row(s)
                    </span>
                  </div>
                  <p className="mt-1.5 text-slate-300">{iss.explanation}</p>
                  {iss.sample_values.length > 0 && (
                    <p className="mt-1 font-mono text-slate-400">
                      Samples: {iss.sample_values.map((v) => String(v)).join(", ")}
                    </p>
                  )}
                </div>
              ))}
            </div>
          )}
        </Card>
      </div>
    </AppShell>
  );
}
