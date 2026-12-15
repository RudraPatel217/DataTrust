"use client";

import React, { useEffect, useState } from "react";
import { AppShell } from "@/components/layout/AppShell";
import { Card, CardHeader } from "@/components/ui/Card";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { Input } from "@/components/ui/Input";
import { Alert } from "@/components/ui/Alert";
import { api, ApiError } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";
import type { SessionInfo } from "@/lib/types";
import { formatDateTime, validatePassword } from "@/lib/validation";

export default function SettingsPage() {
  const { user, refreshUser } = useAuth();
  const [fullName, setFullName] = useState("");
  const [organization, setOrganization] = useState("");
  const [currentPassword, setCurrentPassword] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [sessions, setSessions] = useState<SessionInfo[]>([]);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    if (user) {
      setFullName(user.full_name);
      setOrganization(user.organization || "");
    }
    api
      .listSessions()
      .then(setSessions)
      .catch(() => {});
  }, [user]);

  const handleProfileSave = async (e: React.FormEvent) => {
    e.preventDefault();
    if (fullName.trim().length < 2) {
      setError("Full name must be at least 2 characters.");
      return;
    }
    setError(null);
    setMessage(null);
    setSaving(true);
    try {
      await api.updateProfile({
        full_name: fullName.trim(),
        organization: organization.trim() || null,
      });
      await refreshUser();
      setMessage("Profile updated.");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Profile update failed.");
    } finally {
      setSaving(false);
    }
  };

  const handlePasswordChange = async (e: React.FormEvent) => {
    e.preventDefault();
    const passErr = validatePassword(newPassword);
    if (passErr) {
      setError(passErr);
      return;
    }
    setError(null);
    setMessage(null);
    setSaving(true);
    try {
      const res = await api.changePassword({
        current_password: currentPassword,
        new_password: newPassword,
      });
      setCurrentPassword("");
      setNewPassword("");
      setMessage(res.message);
      const updated = await api.listSessions();
      setSessions(updated);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Password change failed.");
    } finally {
      setSaving(false);
    }
  };

  const handleRevokeOthers = async () => {
    setError(null);
    try {
      const res = await api.revokeOtherSessions();
      setMessage(res.message);
      setSessions(await api.listSessions());
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Unable to revoke sessions.");
    }
  };

  return (
    <AppShell>
      <div className="mx-auto max-w-3xl space-y-6">
        <div>
          <h1 className="text-2xl font-semibold text-slate-100">Account settings</h1>
          <p className="mt-1 text-sm text-slate-400">
            Manage your profile, password credentials, and active authenticated sessions
          </p>
        </div>

        {error && <Alert tone="error">{error}</Alert>}
        {message && <Alert tone="success">{message}</Alert>}

        <Card>
          <CardHeader title="Profile details" />
          <form onSubmit={handleProfileSave} className="space-y-4">
            <Input
              label="Full name"
              value={fullName}
              onChange={(e) => setFullName(e.target.value)}
              required
            />
            <Input
              label="Organization"
              value={organization}
              onChange={(e) => setOrganization(e.target.value)}
            />
            <Button type="submit" loading={saving}>Save profile</Button>
          </form>
        </Card>

        <Card>
          <CardHeader
            title="Change password"
            description="Updating your password automatically signs out all other active sessions"
          />
          <form onSubmit={handlePasswordChange} className="space-y-4">
            <Input
              label="Current password"
              type="password"
              value={currentPassword}
              onChange={(e) => setCurrentPassword(e.target.value)}
              required
            />
            <Input
              label="New password"
              type="password"
              value={newPassword}
              onChange={(e) => setNewPassword(e.target.value)}
              hint="At least 12 characters with upper, lower, number, and symbol"
              required
            />
            <Button type="submit" variant="secondary" loading={saving}>
              Update password
            </Button>
          </form>
        </Card>

        <Card>
          <CardHeader
            title="Active sessions"
            action={
              <Button variant="secondary" size="sm" onClick={handleRevokeOthers}>
                Revoke other sessions
              </Button>
            }
          />
          <div className="space-y-2.5">
            {sessions.map((s) => (
              <div
                key={s.id}
                className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-slate-200/10 bg-[#111c33]/60 px-3.5 py-2.5 text-xs"
              >
                <div>
                  <p className="font-mono text-slate-200">{s.ip_address || "Unknown IP"}</p>
                  <p className="max-w-md truncate text-slate-400">
                    {s.user_agent || "Browser session"}
                  </p>
                </div>
                <div className="flex items-center gap-2.5">
                  {s.is_current && <Badge tone="success">Current</Badge>}
                  <span className="tabular-nums text-slate-400">
                    Last seen {formatDateTime(s.last_seen_at)}
                  </span>
                </div>
              </div>
            ))}
          </div>
        </Card>
      </div>
    </AppShell>
  );
}
