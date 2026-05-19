import { useEffect, useState } from "react";
import { useLocation } from "wouter";
import { authApi } from "@/lib/api";

export default function AuthCallback() {
  const [, setLocation] = useLocation();
  const [message, setMessage] = useState("Completing sign-in...");

  useEffect(() => {
    const run = async () => {
      const params = new URLSearchParams(window.location.search);
      if (params.get("status") === "error") {
        const err = params.get("message") || "Authentication failed";
        setLocation(`/auth/error?message=${encodeURIComponent(err)}`);
        return;
      }

      try {
        const me = await authApi.getMe();
        if (me.is_anonymous) {
          setLocation("/auth/error?message=Could not establish signed-in session");
          return;
        }
        setMessage("Sign-in successful. Redirecting...");
        setTimeout(() => setLocation("/"), 300);
      } catch {
        setLocation("/auth/error?message=Unable to verify session");
      }
    };
    run();
  }, [setLocation]);

  return (
    <div className="min-h-screen flex items-center justify-center bg-background px-4">
      <div className="rounded-xl border border-border bg-card px-6 py-5 text-center shadow-sm">
        <h1 className="text-lg font-semibold text-foreground">Google Sign-In</h1>
        <p className="mt-2 text-sm text-muted-foreground">{message}</p>
      </div>
    </div>
  );
}
