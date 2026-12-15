import Link from "next/link";
import {
  Activity,
  ArrowRight,
  Check,
  Database,
  FileSpreadsheet,
  Lock,
  Radar,
  ShieldCheck,
} from "lucide-react";

export default function LandingPage() {
  const capabilities = [
    {
      icon: FileSpreadsheet,
      title: "Validated ingestion",
      body: "Inspect CSV and XLSX files in isolated subprocesses with magic-byte checks, anti-zip-bomb limits, and private server-side storage.",
    },
    {
      icon: ShieldCheck,
      title: "Explainable rule scoring",
      body: "Score completeness, validity, uniqueness, and consistency out of 100. Accuracy is reported only when independently verifiable.",
    },
    {
      icon: Radar,
      title: "Isolation Forest anomalies",
      body: "Train Scikit-learn Isolation Forest over explicit missing-value pipelines and inspect per-feature explanations without assuming errors.",
    },
    {
      icon: Activity,
      title: "Statistical drift monitoring",
      body: "Compare new uploads against an explicit reference version using KS tests, PSI, Wasserstein distance, and Jensen-Shannon divergence.",
    },
    {
      icon: Database,
      title: "Non-destructive cleaning",
      body: "Review before-and-after cell diffs for every proposed fix. Raw uploads stay immutable; approved edits emit a new dataset version.",
    },
    {
      icon: Lock,
      title: "Hardened exports",
      body: "Download cleaned CSV/XLSX files and audit bundles with automatic spreadsheet formula-injection neutralization.",
    },
  ];

  return (
    <div className="min-h-screen bg-[#070c17] text-slate-100">
      <header className="border-b border-slate-200/10 bg-[#09101f]">
        <div className="mx-auto flex h-16 max-w-6xl items-center justify-between px-4 sm:px-6 lg:px-8">
          <Link href="/" className="flex items-center gap-2.5">
            <span className="flex h-8 w-8 items-center justify-center rounded-lg bg-blue-600 text-xs font-semibold text-white">
              DT
            </span>
            <span className="text-base font-semibold tracking-tight">DataTrust</span>
          </Link>
          <div className="flex items-center gap-4">
            <Link
              href="/login"
              className="text-sm text-slate-300 transition-colors hover:text-slate-100"
            >
              Sign in
            </Link>
            <Link
              href="/register"
              className="inline-flex h-9 items-center rounded-lg bg-blue-600 px-4 text-sm font-medium text-white transition-colors hover:bg-blue-500"
            >
              Create account
            </Link>
          </div>
        </div>
      </header>

      <main className="mx-auto max-w-6xl px-4 py-14 sm:px-6 lg:px-8 lg:py-20">
        <section className="grid items-center gap-12 lg:grid-cols-12">
          <div className="space-y-6 lg:col-span-6">
            <h1 className="max-w-xl text-3xl font-semibold leading-tight tracking-tight text-slate-50 sm:text-4xl">
              Verify dataset quality before it reaches models or reports
            </h1>
            <p className="max-w-xl text-base leading-relaxed text-slate-400">
              DataTrust profiles CSV and Excel workbooks, runs configurable schema and
              cross-column checks, detects duplicates and Isolation Forest anomalies, and
              tracks statistical drift against reference releases.
            </p>
            <div className="flex flex-wrap items-center gap-3 pt-1">
              <Link
                href="/register"
                className="inline-flex h-10 items-center gap-2 rounded-lg bg-blue-600 px-5 text-sm font-medium text-white transition-colors hover:bg-blue-500"
              >
                <span>Start inspecting datasets</span>
                <ArrowRight className="h-4 w-4" strokeWidth={1.5} />
              </Link>
              <Link
                href="/login"
                className="inline-flex h-10 items-center rounded-lg border border-slate-200/10 bg-[#0c1426] px-5 text-sm font-medium text-slate-200 transition-colors hover:bg-[#111c33]"
              >
                Sign in to workspace
              </Link>
            </div>
          </div>

          <div className="lg:col-span-6">
            <div className="rounded-xl border border-slate-200/10 bg-[#0c1426] p-5">
              <div className="flex items-center justify-between border-b border-slate-200/10 pb-3">
                <div>
                  <p className="text-sm font-medium text-slate-100">
                    Quality telemetry specification
                  </p>
                  <p className="text-xs text-slate-400">
                    Illustrative pipeline output structure
                  </p>
                </div>
                <span className="rounded-md border border-blue-500/25 bg-blue-500/10 px-2 py-0.5 font-mono text-xs text-blue-300">
                  v1 raw immutable
                </span>
              </div>

              <div className="mt-4 space-y-3">
                {[
                  { label: "Completeness", value: "Non-null cell ratio", status: "Weighted" },
                  { label: "Validity", value: "Schema, email, phone, range, cross-column", status: "Weighted" },
                  { label: "Uniqueness", value: "Exact, normalized & fuzzy matching", status: "Weighted" },
                  { label: "Consistency", value: "Whitespace, casing & cross-field rules", status: "Weighted" },
                  { label: "Accuracy", value: "Scored only with verified reference values", status: "Gated" },
                ].map((row) => (
                  <div
                    key={row.label}
                    className="flex items-center justify-between rounded-lg border border-slate-200/10 bg-[#111c33]/70 px-3.5 py-2.5"
                  >
                    <div>
                      <p className="text-sm font-medium text-slate-100">{row.label}</p>
                      <p className="text-xs text-slate-400">{row.value}</p>
                    </div>
                    <span className="inline-flex items-center gap-1 font-mono text-xs text-slate-300">
                      <Check className="h-3.5 w-3.5 text-blue-400" strokeWidth={1.5} />
                      {row.status}
                    </span>
                  </div>
                ))}
              </div>
            </div>
          </div>
        </section>

        <section className="mt-20 border-t border-slate-200/10 pt-14">
          <div className="mb-8 max-w-2xl">
            <h2 className="text-xl font-medium text-slate-100">
              Built for operational data rigor
            </h2>
            <p className="mt-2 text-sm text-slate-400">
              Every metric, anomaly flag, and cleaning suggestion links directly to the
              underlying rule or statistical test.
            </p>
          </div>
          <div className="grid gap-6 sm:grid-cols-2 lg:grid-cols-3">
            {capabilities.map((cap) => {
              const Icon = cap.icon;
              return (
                <div
                  key={cap.title}
                  className="rounded-xl border border-slate-200/10 bg-[#0c1426] p-5"
                >
                  <Icon className="mb-3 h-4 w-4 text-blue-400" strokeWidth={1.5} />
                  <h3 className="text-sm font-medium text-slate-100">{cap.title}</h3>
                  <p className="mt-1.5 text-xs leading-relaxed text-slate-400">
                    {cap.body}
                  </p>
                </div>
              );
            })}
          </div>
        </section>
      </main>
    </div>
  );
}
