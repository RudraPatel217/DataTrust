"use client";

import React, { useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { FileUp, FileSpreadsheet } from "lucide-react";
import { AppShell } from "@/components/layout/AppShell";
import { Card } from "@/components/ui/Card";
import { Button } from "@/components/ui/Button";
import { Input } from "@/components/ui/Input";
import { Alert } from "@/components/ui/Alert";
import { api, ApiError } from "@/lib/api";
import { formatBytes } from "@/lib/validation";

export default function UploadDatasetPage() {
  const router = useRouter();
  const inputRef = useRef<HTMLInputElement | null>(null);
  const [file, setFile] = useState<File | null>(null);
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [retentionDays, setRetentionDays] = useState("90");
  const [dragging, setDragging] = useState(false);
  const [progress, setProgress] = useState(0);
  const [uploading, setUploading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const handleSelectedFile = (candidate: File | null) => {
    if (!candidate) return;
    const lower = candidate.name.toLowerCase();
    if (!lower.endsWith(".csv") && !lower.endsWith(".xlsx")) {
      setError("Only CSV (.csv) and Excel (.xlsx) files are supported.");
      return;
    }
    setError(null);
    setFile(candidate);
    if (!name.trim()) {
      setName(candidate.name.replace(/\.(csv|xlsx)$/i, ""));
    }
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!file) {
      setError("Select a CSV or XLSX file to upload.");
      return;
    }
    const days = Number(retentionDays);
    if (!Number.isInteger(days) || days < 1 || days > 3650) {
      setError("Retention days must be an integer between 1 and 3650.");
      return;
    }

    setError(null);
    setUploading(true);
    setProgress(0);
    const formData = new FormData();
    formData.append("file", file);
    if (name.trim()) formData.append("name", name.trim());
    if (description.trim()) formData.append("description", description.trim());
    formData.append("retention_days", String(days));

    try {
      const created = await api.uploadDatasetWithProgress(formData, setProgress);
      router.push(`/datasets/${created.id}`);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Upload failed.");
      setUploading(false);
    }
  };

  return (
    <AppShell>
      <div className="mx-auto max-w-2xl space-y-6">
        <div>
          <h1 className="text-2xl font-semibold text-slate-100">Upload dataset</h1>
          <p className="mt-1 text-sm text-slate-400">
            Files are validated by content signature, parsed in an isolated subprocess, and
            stored privately outside public web paths
          </p>
        </div>

        {error && <Alert tone="error">{error}</Alert>}

        <Card>
          <form onSubmit={handleSubmit} className="space-y-5">
            <div
              onDragOver={(e) => {
                e.preventDefault();
                setDragging(true);
              }}
              onDragLeave={() => setDragging(false)}
              onDrop={(e) => {
                e.preventDefault();
                setDragging(false);
                handleSelectedFile(e.dataTransfer.files?.[0] || null);
              }}
              onClick={() => inputRef.current?.click()}
              role="button"
              tabIndex={0}
              onKeyDown={(e) => {
                if (e.key === "Enter" || e.key === " ") inputRef.current?.click();
              }}
              className={`cursor-pointer rounded-xl border border-dashed px-6 py-10 text-center transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-500/70 ${
                dragging
                  ? "border-blue-400 bg-blue-500/10"
                  : "border-slate-200/15 bg-[#111c33]/50 hover:border-slate-200/30"
              }`}
            >
              <input
                ref={inputRef}
                type="file"
                accept=".csv,.xlsx"
                className="hidden"
                onChange={(e) => handleSelectedFile(e.target.files?.[0] || null)}
              />
              {file ? (
                <div className="flex flex-col items-center gap-2">
                  <FileSpreadsheet className="h-7 w-7 text-blue-400" strokeWidth={1.5} />
                  <p className="text-sm font-medium text-slate-100">{file.name}</p>
                  <p className="font-mono text-xs tabular-nums text-slate-400">
                    {formatBytes(file.size)}
                  </p>
                </div>
              ) : (
                <div className="flex flex-col items-center gap-2">
                  <FileUp className="h-7 w-7 text-slate-400" strokeWidth={1.5} />
                  <p className="text-sm font-medium text-slate-200">
                    Drop a CSV or XLSX file here, or click to browse
                  </p>
                  <p className="text-xs text-slate-500">
                    Max 25 MB, 250,000 rows, 200 columns; macros and external links rejected
                  </p>
                </div>
              )}
            </div>

            <Input
              label="Dataset name"
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder="Customer transactions Q4"
            />
            <Input
              label="Description (optional)"
              value={description}
              onChange={(e) => setDescription(e.target.value)}
              placeholder="Source table or business context"
            />
            <Input
              label="Retention policy (days)"
              type="number"
              min={1}
              max={3650}
              value={retentionDays}
              onChange={(e) => setRetentionDays(e.target.value)}
            />

            {uploading && (
              <div className="space-y-1.5">
                <div className="flex justify-between text-xs text-slate-300">
                  <span>Uploading and profiling...</span>
                  <span className="font-mono tabular-nums">{progress}%</span>
                </div>
                <div className="h-2 w-full overflow-hidden rounded-full bg-slate-800">
                  <div
                    className="h-full bg-blue-500 transition-[width] duration-200"
                    style={{ width: `${progress}%` }}
                  />
                </div>
              </div>
            )}

            <div className="flex justify-end gap-3">
              <Button
                variant="secondary"
                onClick={() => router.push("/dashboard")}
                disabled={uploading}
              >
                Cancel
              </Button>
              <Button type="submit" loading={uploading}>
                Upload & run initial profile
              </Button>
            </div>
          </form>
        </Card>
      </div>
    </AppShell>
  );
}
