import { useState } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import { useToast } from "../../context/ToastContext";
import { authStorage, errorMessage, operatorName, post } from "../../services/api";
import { Button, ErrorNote, Panel, inputCls } from "../ui";
import FormField from "./FormField";
import PasswordInput from "./PasswordInput";

type AuthMode = "login" | "register" | "verify";

interface AuthResp {
  access_token: string;
  refresh_token: string;
  verification_token?: string;
  user: { username: string; email_verified?: boolean };
  organization?: { id: number };
  organization_id?: number;
}

export default function AuthForm() {
  const [params] = useSearchParams();
  const initialMode: AuthMode = params.get("mode") === "register" ? "register" : "login";
  const [mode, setMode] = useState<AuthMode>(initialMode);

  const [fullName, setFullName] = useState("");
  const [email, setEmail] = useState("");
  const [username, setUsername] = useState("");
  const [orgName, setOrgName] = useState("");
  const [password, setPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [rememberMe, setRememberMe] = useState(true);
  const [verifyToken, setVerifyToken] = useState("");

  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const toast = useToast();
  const nav = useNavigate();

  const switchMode = (next: AuthMode) => {
    setErr(null);
    setMode(next);
  };

  const handleResend = async () => {
    if (!email.trim()) {
      setErr("Enter your email address first to resend verification.");
      return;
    }
    setBusy(true);
    setErr(null);
    try {
      const res = await post<{ verification_token?: string }>("/auth/resend-verification", { email });
      if (res.verification_token) setVerifyToken(res.verification_token);
      toast("Verification instructions sent.", "ok");
    } catch (ex) {
      setErr(errorMessage(ex));
    } finally {
      setBusy(false);
    }
  };

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setErr(null);

    if (mode === "register" && password !== confirmPassword) {
      setErr("Passwords do not match.");
      return;
    }

    setBusy(true);
    try {
      if (mode === "verify") {
        await post("/auth/verify-email", { token: verifyToken });
        toast("Email verified! Continuing to onboarding.", "ok");
        nav("/onboarding");
      } else if (mode === "register") {
        const res = await post<AuthResp>("/auth/register", {
          email,
          username,
          full_name: fullName,
          password,
          organization_name: orgName || undefined,
        });
        authStorage.setSession(res.access_token, res.refresh_token, res.organization?.id ?? null);
        operatorName.set(res.user.username);
        if (res.verification_token) {
          setVerifyToken(res.verification_token);
          toast("Account created! Verify your email to continue.", "ok");
          setMode("verify");
        } else {
          toast("Account & organization created.", "ok");
          nav("/onboarding");
        }
      } else {
        const res = await post<AuthResp>("/auth/login", { email_or_username: email, password });
        authStorage.setSession(
          res.access_token,
          rememberMe ? res.refresh_token : undefined,
          res.organization_id ?? null,
        );
        operatorName.set(res.user.username);
        toast("Signed in.", "ok");
        nav("/");
      }
    } catch (ex) {
      setErr(errorMessage(ex));
    } finally {
      setBusy(false);
    }
  };

  return (
    <Panel className="border-rule bg-navy-800/95 p-6 shadow-2xl sm:p-7">
      <div className="mb-5">
        <h2 className="text-xl font-semibold text-ink">
          {mode === "register"
            ? "Create your workspace"
            : mode === "login"
            ? "Sign in to IncidentPilot"
            : "Verify your email"}
        </h2>
        <p className="mt-1 text-xs text-mute">
          {mode === "register"
            ? "Start monitoring your applications with AI-assisted root cause analysis."
            : mode === "login"
            ? "Access your organization's live incidents and telemetry."
            : "Enter the verification token issued for your account."}
        </p>
      </div>

      <ErrorNote error={err} />

      <form onSubmit={submit} className="mt-4 flex flex-col gap-3.5">
          {mode === "register" && (
            <FormField label="Full name" htmlFor="auth-fullname">
              <input
                id="auth-fullname"
                className={inputCls}
                value={fullName}
                onChange={(e) => setFullName(e.target.value)}
                placeholder="Alex Rivera"
                required
                autoComplete="name"
              />
            </FormField>
          )}

          {mode !== "verify" && (
            <FormField
              label={mode === "login" ? "Email or username" : "Work email"}
              htmlFor="auth-email"
            >
              <input
                id="auth-email"
                type={mode === "login" ? "text" : "email"}
                className={inputCls}
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder={mode === "login" ? "alex@company.com or alex_sre" : "alex@company.com"}
                required
                autoComplete="email"
              />
            </FormField>
          )}

          {mode === "register" && (
            <>
              <div className="grid gap-3 sm:grid-cols-2">
                <FormField label="Username" htmlFor="auth-username">
                  <input
                    id="auth-username"
                    className={inputCls}
                    value={username}
                    onChange={(e) => setUsername(e.target.value)}
                    placeholder="alex_sre"
                    required
                    minLength={2}
                    autoComplete="username"
                  />
                </FormField>
                <FormField label="Organization name" htmlFor="auth-org">
                  <input
                    id="auth-org"
                    className={inputCls}
                    value={orgName}
                    onChange={(e) => setOrgName(e.target.value)}
                    placeholder="Acme Engineering"
                  />
                </FormField>
              </div>
            </>
          )}

          {(mode === "login" || mode === "register") && (
            <FormField
              label="Password"
              htmlFor="auth-password"
              hint={mode === "register" ? "Minimum 8 characters." : undefined}
            >
              <PasswordInput
                id="auth-password"
                value={password}
                onChange={setPassword}
                minLength={mode === "register" ? 8 : 1}
                required
                showStrength={mode === "register"}
                autoComplete={mode === "register" ? "new-password" : "current-password"}
              />
            </FormField>
          )}

          {mode === "register" && (
            <FormField
              label="Confirm password"
              htmlFor="auth-confirm"
              error={confirmPassword && password !== confirmPassword ? "Passwords do not match" : null}
            >
              <PasswordInput
                id="auth-confirm"
                value={confirmPassword}
                onChange={setConfirmPassword}
                minLength={8}
                required
                autoComplete="new-password"
              />
            </FormField>
          )}

          {mode === "login" && (
            <div className="flex items-center text-xs">
              <label className="inline-flex items-center gap-2 text-mute">
                <input
                  type="checkbox"
                  checked={rememberMe}
                  onChange={(e) => setRememberMe(e.target.checked)}
                  className="accent-[#35D6E8]"
                />
                Remember me
              </label>
            </div>
          )}

          {mode === "verify" && (
            <FormField
              label="Verification token"
              htmlFor="auth-verify"
              hint="Check your inbox or use the development verification token provided."
            >
              <input
                id="auth-verify"
                className={`${inputCls} font-mono`}
                value={verifyToken}
                onChange={(e) => setVerifyToken(e.target.value)}
                placeholder="Paste verification token"
                required
              />
            </FormField>
          )}

          <Button kind="primary" type="submit" disabled={busy} className="mt-1 w-full py-2.5">
            {busy
              ? "Working..."
              : mode === "register"
              ? "Create Account"
              : mode === "login"
              ? "Sign In"
              : "Verify Email"}
          </Button>

          {mode === "verify" && (
            <Button type="button" disabled={busy} onClick={handleResend} className="w-full">
              Resend Verification
            </Button>
          )}
        </form>

      <div className="mt-5 border-t border-rule pt-4 text-center text-xs text-mute">
        {mode === "register" ? (
          <>
            Already have an account?{" "}
            <button type="button" onClick={() => switchMode("login")} className="font-medium text-cyan hover:underline">
              Sign In
            </button>
          </>
        ) : mode === "login" ? (
          <>
            New to IncidentPilot AI?{" "}
            <button type="button" onClick={() => switchMode("register")} className="font-medium text-cyan hover:underline">
              Create Account
            </button>
          </>
        ) : (
          <button type="button" onClick={() => switchMode("login")} className="font-medium text-cyan hover:underline">
            Back to Sign In
          </button>
        )}
      </div>
    </Panel>
  );
}
