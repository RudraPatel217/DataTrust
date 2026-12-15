"use client";

import React, { useState } from "react";
import Link from "next/link";
import { api, ApiError } from "@/lib/api";
import { validateEmail, validatePassword } from "@/lib/validation";
import { Button } from "@/components/ui/Button";
import { Input } from "@/components/ui/Input";
import { Alert } from "@/components/ui/Alert";

export default function ResetPasswordPage() {
  const [email, setEmail] = useState("");
  const [token, setToken] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [statusMsg, setStatusMsg] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  const handleRequest = async (e: React.FormEvent) => {
    e.preventDefault();
    const err = validateEmail(email);
    if (err) {
      setError(err);
      return;
    }
    setError(null);
    setLoading(true);
    try {
      const res = await api.requestPasswordReset(email.trim());
      setStatusMsg(res.message);
    } catch (e2) {
      setError(e2 instanceof ApiError ? e2.message : "Failed to request reset.");
    } finally {
      setLoading(false);
    }
  };

  const handleConfirm = async (e: React.FormEvent) => {
    e.preventDefault();
    if (token.trim().length < 16) {
      setError("Enter a valid reset token");
      return;
    }
    const passErr = validatePassword(newPassword);
    if (passErr) {
      setError(passErr);
      return;
    }
    setError(null);
    setLoading(true);
    try {
      const res = await api.confirmPasswordReset({
        token: token.trim(),
        new_password: newPassword,
      });
      setStatusMsg(res.message);
      setToken("");
      setNewPassword("");
    } catch (e2) {
      setError(e2 instanceof ApiError ? e2.message : "Failed to confirm reset.");
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="flex min-h-screen items-center justify-center bg-[#070c17] px-4 py-12">
      <div className="w-full max-w-md space-y-6 rounded-xl border border-slate-200/10 bg-[#0c1426] p-6 sm:p-8">
        <div>
          <h1 className="text-xl font-semibold text-slate-100">Reset password</h1>
          <p className="mt-1 text-sm text-slate-400">
            Request a single-use expiring token or apply one you received
          </p>
        </div>

        {error && <Alert tone="error">{error}</Alert>}
        {statusMsg && <Alert tone="success">{statusMsg}</Alert>}

        <form onSubmit={handleRequest} className="space-y-3 border-b border-slate-200/10 pb-5">
          <Input
            label="Account email"
            type="email"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            placeholder="analyst@company.com"
          />
          <Button type="submit" variant="secondary" className="w-full" loading={loading}>
            Request reset token
          </Button>
        </form>

        <form onSubmit={handleConfirm} className="space-y-3">
          <Input
            label="Reset token"
            value={token}
            onChange={(e) => setToken(e.target.value)}
            placeholder="Paste single-use token"
          />
          <Input
            label="New password"
            type="password"
            value={newPassword}
            onChange={(e) => setNewPassword(e.target.value)}
            hint="At least 12 characters with upper, lower, number, and symbol"
          />
          <Button type="submit" className="w-full" loading={loading}>
            Confirm password reset
          </Button>
        </form>

        <p className="text-center text-xs text-slate-400">
          <Link href="/login" className="text-blue-400 hover:text-blue-300">
            Back to sign in
          </Link>
        </p>
      </div>
    </div>
  );
}
