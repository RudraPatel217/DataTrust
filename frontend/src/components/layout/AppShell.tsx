"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import {
  Activity,
  BarChart3,
  CheckCircle2,
  CopyCheck,
  Database,
  FileDown,
  LayoutDashboard,
  LogOut,
  Menu,
  Radar,
  Settings,
  ShieldCheck,
  Sparkles,
  Upload,
  X,
} from "lucide-react";
import { useAuth } from "@/lib/auth-context";

interface AppShellProps {
  children: React.ReactNode;
  datasetId?: string;
  datasetName?: string;
}

export function AppShell({ children, datasetId, datasetName }: AppShellProps) {
  const { user, loading, logout } = useAuth();
  const pathname = usePathname();
  const router = useRouter();
  const [mobileOpen, setMobileOpen] = useState(false);

  useEffect(() => {
    if (!loading && !user) {
      router.replace("/login");
    }
  }, [loading, user, router]);

  if (loading || !user) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-[#070c17] text-sm text-slate-400">
        Verifying session...
      </div>
    );
  }

  const primaryNav = [
    { href: "/dashboard", label: "Dashboard", icon: LayoutDashboard },
    { href: "/datasets/upload", label: "Upload dataset", icon: Upload },
    { href: "/settings", label: "Account settings", icon: Settings },
  ];

  const datasetNav = datasetId
    ? [
        { href: `/datasets/${datasetId}`, label: "Overview & preview", icon: Database },
        { href: `/datasets/${datasetId}/profiling`, label: "Data profiling", icon: BarChart3 },
        { href: `/datasets/${datasetId}/quality`, label: "Quality & validation", icon: ShieldCheck },
        { href: `/datasets/${datasetId}/duplicates`, label: "Duplicate detection", icon: CopyCheck },
        { href: `/datasets/${datasetId}/anomalies`, label: "Anomaly detection", icon: Radar },
        { href: `/datasets/${datasetId}/drift`, label: "Drift monitoring", icon: Activity },
        { href: `/datasets/${datasetId}/cleaning`, label: "Cleaning review", icon: Sparkles },
        { href: `/datasets/${datasetId}/reports`, label: "Reports & export", icon: FileDown },
      ]
    : [];

  const handleLogout = async () => {
    await logout();
    router.push("/login");
  };

  const navContent = (
    <div className="flex h-full flex-col justify-between p-4">
      <div className="space-y-6">
        <div className="flex items-center justify-between px-2">
          <Link href="/dashboard" className="flex items-center gap-2.5 text-slate-100">
            <span className="flex h-7 w-7 items-center justify-center rounded-md bg-blue-600 text-xs font-semibold text-white">
              DT
            </span>
            <span className="text-sm font-semibold tracking-tight">DataTrust</span>
          </Link>
          <button
            type="button"
            onClick={() => setMobileOpen(false)}
            className="rounded-md p-1 text-slate-400 hover:text-slate-100 lg:hidden"
            aria-label="Close navigation"
          >
            <X className="h-4 w-4" strokeWidth={1.5} />
          </button>
        </div>

        <nav className="space-y-1" aria-label="Primary navigation">
          {primaryNav.map((item) => {
            const Icon = item.icon;
            const active = pathname === item.href;
            return (
              <Link
                key={item.href}
                href={item.href}
                onClick={() => setMobileOpen(false)}
                className={`flex h-9 items-center gap-2.5 rounded-lg px-2.5 text-sm transition-colors ${
                  active
                    ? "bg-[#111c33] text-slate-100 border border-slate-200/10"
                    : "text-slate-400 hover:bg-[#0e172a] hover:text-slate-200"
                }`}
              >
                <Icon className="h-4 w-4 shrink-0" strokeWidth={1.5} />
                <span className="truncate">{item.label}</span>
              </Link>
            );
          })}
        </nav>

        {datasetNav.length > 0 && (
          <div className="space-y-2 border-t border-slate-200/10 pt-4">
            <div className="px-2.5">
              <p className="truncate text-xs font-medium text-slate-300">
                {datasetName || "Active dataset"}
              </p>
            </div>
            <nav className="space-y-1" aria-label="Dataset navigation">
              {datasetNav.map((item) => {
                const Icon = item.icon;
                const active = pathname === item.href;
                return (
                  <Link
                    key={item.href}
                    href={item.href}
                    onClick={() => setMobileOpen(false)}
                    className={`flex h-8 items-center gap-2.5 rounded-lg px-2.5 text-sm transition-colors ${
                      active
                        ? "bg-blue-600/15 text-blue-300 border border-blue-500/25"
                        : "text-slate-400 hover:bg-[#0e172a] hover:text-slate-200"
                    }`}
                  >
                    <Icon className="h-4 w-4 shrink-0" strokeWidth={1.5} />
                    <span className="truncate">{item.label}</span>
                  </Link>
                );
              })}
            </nav>
          </div>
        )}
      </div>

      <div className="space-y-3 border-t border-slate-200/10 pt-4">
        <div className="flex items-center gap-2.5 px-2">
          <span className="h-2 w-2 rounded-full bg-emerald-400" aria-hidden="true" />
          <div className="min-w-0">
            <p className="truncate text-xs font-medium text-slate-200">{user.full_name}</p>
            <p className="truncate text-xs text-slate-500">{user.email}</p>
          </div>
        </div>
        <button
          type="button"
          onClick={handleLogout}
          className="flex h-8 w-full items-center gap-2 rounded-lg px-2.5 text-xs text-slate-400 transition-colors hover:bg-[#111c33] hover:text-slate-200"
        >
          <LogOut className="h-3.5 w-3.5" strokeWidth={1.5} />
          <span>Sign out</span>
        </button>
      </div>
    </div>
  );

  return (
    <div className="min-h-screen bg-[#070c17] text-slate-100 lg:flex">
      {/* Desktop sidebar */}
      <aside className="hidden w-60 shrink-0 border-r border-slate-200/10 bg-[#09101f] lg:block">
        <div className="sticky top-0 h-screen overflow-y-auto">{navContent}</div>
      </aside>

      {/* Mobile header */}
      <div className="flex h-14 items-center justify-between border-b border-slate-200/10 bg-[#09101f] px-4 lg:hidden">
        <Link href="/dashboard" className="flex items-center gap-2 text-slate-100">
          <span className="flex h-7 w-7 items-center justify-center rounded-md bg-blue-600 text-xs font-semibold text-white">
            DT
          </span>
          <span className="text-sm font-semibold">DataTrust</span>
        </Link>
        <button
          type="button"
          onClick={() => setMobileOpen(true)}
          className="rounded-lg border border-slate-200/10 p-2 text-slate-300 hover:bg-[#111c33]"
          aria-label="Open navigation"
        >
          <Menu className="h-4 w-4" strokeWidth={1.5} />
        </button>
      </div>

      {/* Mobile drawer */}
      {mobileOpen && (
        <div className="fixed inset-0 z-50 flex lg:hidden">
          <div
            className="fixed inset-0 bg-black/60"
            onClick={() => setMobileOpen(false)}
          />
          <aside className="relative z-10 w-64 border-r border-slate-200/10 bg-[#09101f]">
            {navContent}
          </aside>
        </div>
      )}

      {/* Main fluid workspace */}
      <main className="min-w-0 flex-1">
        <div className="mx-auto max-w-6xl px-4 py-6 sm:px-6 lg:px-8">
          {children}
        </div>
      </main>
    </div>
  );
}

export function StatusPill({ status }: { status: string }) {
  const tone =
    status === "completed" || status === "ready" || status === "approved" || status === "applied"
      ? "text-emerald-300"
      : status === "failed" || status === "rejected"
      ? "text-rose-300"
      : "text-blue-300";
  return (
    <span className={`inline-flex items-center gap-1.5 text-xs font-medium ${tone}`}>
      <CheckCircle2 className="h-3.5 w-3.5" strokeWidth={1.5} />
      {status}
    </span>
  );
}
