import { AlertCircle } from "lucide-react";
import { authApi } from "@/lib/api";

export default function AuthError() {
  const params = new URLSearchParams(window.location.search);
  const message = params.get("message") || "Authentication failed. Please try again.";

  return (
    <div className="min-h-screen flex items-center justify-center bg-background px-4">
      <div className="w-full max-w-md rounded-xl border border-border bg-card p-6 shadow-sm">
        <div className="flex items-center gap-3">
          <AlertCircle className="h-6 w-6 text-destructive" />
          <h1 className="text-lg font-semibold text-foreground">Sign-in failed</h1>
        </div>
        <p className="mt-3 text-sm text-muted-foreground">{message}</p>
        <button
          type="button"
          onClick={() => {
            window.location.href = authApi.getGoogleLoginUrl();
          }}
          className="mt-5 w-full rounded-lg bg-primary px-4 py-2 text-sm font-medium text-primary-foreground hover:bg-primary/90"
        >
          Try Google Sign-In Again
        </button>
      </div>
    </div>
  );
}
