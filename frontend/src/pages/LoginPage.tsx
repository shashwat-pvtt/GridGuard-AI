import React, { useState } from "react";
import { Navigate, useNavigate } from "react-router-dom";
import { Activity, AlertTriangle, Lock, ShieldCheck } from "lucide-react";
import { useAuth } from "../context/AuthContext";

export function LoginPage() {
  const { isAuthenticated, login } = useAuth();
  const navigate = useNavigate();

  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  if (isAuthenticated) {
    return <Navigate to="/" replace />;
  }

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setSubmitting(true);
    try {
      await login(username.trim(), password);
      navigate("/", { replace: true });
    } catch (err) {
      setError(err instanceof Error ? err.message : "Authentication failed.");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="flex min-h-screen items-center justify-center bg-[#0e1114] px-4 py-12 text-[#f3f1eb]">
      <div className="w-full max-w-md rounded-lg border border-[#262e38] bg-[#14181d] p-7 shadow-lg">
        <div className="flex items-center gap-3">
          <div className="flex h-10 w-10 items-center justify-center rounded border border-cyan-500/40 bg-cyan-500/10 text-cyan-300">
            <Activity className="h-5 w-5" />
          </div>
          <div>
            <h1 className="text-lg font-semibold tracking-tight text-[#f3f1eb]">
              GridGuard AI
            </h1>
            <p className="font-mono text-[11px] uppercase tracking-wider text-[#6b7582]">
              Grid Monitoring Console
            </p>
          </div>
        </div>

        <p className="mt-5 text-xs leading-relaxed text-[#9aa4b0]">
          Sign in with your configured administrator credentials to inspect feeder assets,
          transformer telemetry, predictive analytics, and multi-agent diagnostic reports.
        </p>

        {error ? (
          <div className="mt-4 flex items-start gap-2 rounded border border-red-500/30 bg-red-500/10 px-3 py-2.5 text-xs text-red-200">
            <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-red-400" />
            <span>{error}</span>
          </div>
        ) : null}

        <form onSubmit={(e) => void handleSubmit(e)} className="mt-5 space-y-4">
          <div>
            <label
              htmlFor="username"
              className="block text-xs font-medium uppercase tracking-wider text-[#9aa4b0]"
            >
              Username
            </label>
            <input
              id="username"
              type="text"
              autoComplete="username"
              required
              value={username}
              onChange={(e) => setUsername(e.target.value)}
              placeholder="Administrator username"
              className="mt-1.5 w-full rounded border border-[#2a333e] bg-[#0e1114] px-3 py-2 text-sm text-[#f3f1eb] placeholder-[#6b7582] focus:border-cyan-500/60 focus:outline-none"
            />
          </div>

          <div>
            <label
              htmlFor="password"
              className="block text-xs font-medium uppercase tracking-wider text-[#9aa4b0]"
            >
              Password
            </label>
            <input
              id="password"
              type="password"
              autoComplete="current-password"
              required
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              placeholder="Administrator password"
              className="mt-1.5 w-full rounded border border-[#2a333e] bg-[#0e1114] px-3 py-2 text-sm text-[#f3f1eb] placeholder-[#6b7582] focus:border-cyan-500/60 focus:outline-none"
            />
          </div>

          <button
            type="submit"
            disabled={submitting}
            className="flex w-full items-center justify-center gap-2 rounded border border-cyan-500/40 bg-cyan-500/15 px-4 py-2.5 text-sm font-semibold text-cyan-200 transition-colors hover:bg-cyan-500/25 disabled:cursor-not-allowed disabled:opacity-60"
          >
            <Lock className="h-4 w-4" />
            <span>{submitting ? "Authenticating..." : "Sign In"}</span>
          </button>
        </form>

        <div className="mt-6 flex items-center gap-2 border-t border-[#262e38] pt-4 text-[11px] text-[#6b7582]">
          <ShieldCheck className="h-3.5 w-3.5 shrink-0 text-cyan-400" />
          <span>Protected by signed JWT sessions. Monitoring &amp; decision support only.</span>
        </div>
      </div>
    </div>
  );
}
