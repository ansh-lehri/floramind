import { useEffect, useState } from "react";
import { Menu, Settings, X } from "lucide-react";
import { Link } from "wouter";
import { authApi } from "@/lib/api";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";

export function Navbar() {
  const [menuOpen, setMenuOpen] = useState(false);
  const [isSignedIn, setIsSignedIn] = useState(false);
  const [authChecked, setAuthChecked] = useState(false);
  const [theme, setTheme] = useState<string>(() => {
    if (typeof window !== "undefined") {
      return localStorage.getItem("floramind-theme") || "light";
    }
    return "light";
  });

  useEffect(() => {
    document.documentElement.setAttribute("data-theme", theme);
    localStorage.setItem("floramind-theme", theme);
  }, [theme]);

  useEffect(() => {
    const initAuth = async () => {
      try {
        const me = await authApi.getMe();
        const signedIn = me.is_anonymous === false;
        setIsSignedIn(signedIn);
      } catch {
        setIsSignedIn(false);
      } finally {
        setAuthChecked(true);
      }
    };
    initAuth();
  }, []);

  const handleSignIn = () => {
    window.location.href = authApi.getGoogleLoginUrl();
  };

  const handleSignOut = async () => {
    try {
      await authApi.logout();
    } catch {
      // Best-effort logout. UI still resets to guest.
    }
    localStorage.setItem("floramind-theme", "light");
    document.documentElement.setAttribute("data-theme", "light");
    setTheme("light");
    setIsSignedIn(false);
    setMenuOpen(false);
  };

  const themeOptions = [
    { id: "light", label: "Light", swatch: "bg-white border-[#D0D8D3]" },
    { id: "dark", label: "Dark", swatch: "bg-[#0D1F17] border-[#2A4D3A]" },
    { id: "warm", label: "Warm", swatch: "bg-[#FFFCF8] border-[#D5CCC3]" },
  ] as const;

  return (
    <nav className="w-full border-b border-border/40 bg-background/80 backdrop-blur-md sticky top-0 z-50">
      <div className="container mx-auto px-3 sm:px-4 h-14 sm:h-16 flex items-center justify-between">
        {/* Logo - always visible */}
        <Link href="/">
          <div className="flex items-center gap-1.5 sm:gap-2 cursor-pointer">
            <div className="bg-primary w-8 h-8 sm:w-9 sm:h-9 rounded-lg flex items-center justify-center shrink-0">
              <svg width="20" height="20" viewBox="0 0 30 30" fill="none" xmlns="http://www.w3.org/2000/svg">
                {/* Left lobe */}
                <path d="M15 4C10 4 7 8 7 13C7 17 9 20 12 21L12 17C10 16 9 14 9 12C9 9 11 7 14 7L14 4Z" fill="#b7e4c7"/>
                {/* Right lobe */}
                <path d="M15 4C20 4 23 8 23 13C23 17 21 20 18 21L18 17C20 16 21 14 21 12C21 9 19 7 16 7L16 4Z" fill="#b7e4c7"/>
                {/* Stem */}
                <rect x="14" y="20" width="2" height="6" rx="1" fill="#b7e4c7"/>
                {/* Left hole (characteristic monstera fenestration) */}
                <ellipse cx="11.5" cy="14" rx="1.5" ry="2" fill="#2D6A4F"/>
                {/* Right hole */}
                <ellipse cx="18.5" cy="14" rx="1.5" ry="2" fill="#2D6A4F"/>
              </svg>
            </div>
            <span className="text-lg sm:text-xl font-serif font-bold text-foreground tracking-tight">
              FloraMind
            </span>
          </div>
        </Link>

        {/* Desktop Nav - hidden on mobile */}
        <div className="hidden md:flex items-center gap-4 lg:gap-6 text-sm font-medium text-muted-foreground">
          {isSignedIn && (
            <>
              <a href="#" className="hover:text-primary transition-colors">Gallery</a>
              <a href="#" className="hover:text-primary transition-colors">Care Guide</a>
              <a href="#" className="hover:text-primary transition-colors">About</a>
              <DropdownMenu>
                <DropdownMenuTrigger asChild>
                  <button className="inline-flex items-center gap-1 rounded-full border border-border px-3 py-1.5 text-foreground hover:bg-secondary/70 transition-colors">
                    <Settings className="w-3.5 h-3.5" />
                    Settings
                  </button>
                </DropdownMenuTrigger>
                <DropdownMenuContent align="end" className="w-44">
                  <DropdownMenuLabel>Theme</DropdownMenuLabel>
                  {themeOptions.map((option) => (
                    <DropdownMenuItem
                      key={option.id}
                      onClick={() => setTheme(option.id)}
                      className="flex items-center justify-between"
                    >
                      <span>{option.label}</span>
                      <span
                        className={`h-3.5 w-3.5 rounded-full border ${option.swatch} ${theme === option.id ? "ring-2 ring-primary/60 ring-offset-1" : ""}`}
                      />
                    </DropdownMenuItem>
                  ))}
                  <DropdownMenuSeparator />
                  <DropdownMenuItem onClick={handleSignOut}>Sign Out</DropdownMenuItem>
                </DropdownMenuContent>
              </DropdownMenu>
            </>
          )}
          {!isSignedIn && authChecked && (
            <button
              onClick={handleSignIn}
              className="bg-primary text-primary-foreground px-3 lg:px-4 py-1.5 lg:py-2 rounded-full hover:bg-primary/90 transition-all shadow-sm hover:shadow-md text-sm"
            >
              Sign In
            </button>
          )}
        </div>

        {/* Mobile: Sign In + Hamburger */}
        <div className="flex md:hidden items-center gap-2">
          {!isSignedIn && authChecked && (
            <button
              onClick={handleSignIn}
              className="bg-primary text-primary-foreground px-3 py-1.5 rounded-full text-xs font-medium"
            >
              Sign In
            </button>
          )}
          {isSignedIn && (
            <DropdownMenu>
              <DropdownMenuTrigger asChild>
                <button
                  className="p-2 text-foreground border border-border rounded-lg"
                  aria-label="Open settings"
                >
                  <Settings className="w-4 h-4" />
                </button>
              </DropdownMenuTrigger>
              <DropdownMenuContent align="end" className="w-44">
                <DropdownMenuLabel>Theme</DropdownMenuLabel>
                {themeOptions.map((option) => (
                  <DropdownMenuItem
                    key={option.id}
                    onClick={() => setTheme(option.id)}
                    className="flex items-center justify-between"
                  >
                    <span>{option.label}</span>
                    <span
                      className={`h-3.5 w-3.5 rounded-full border ${option.swatch} ${theme === option.id ? "ring-2 ring-primary/60 ring-offset-1" : ""}`}
                    />
                  </DropdownMenuItem>
                ))}
                <DropdownMenuSeparator />
                <DropdownMenuItem onClick={handleSignOut}>Sign Out</DropdownMenuItem>
              </DropdownMenuContent>
            </DropdownMenu>
          )}
          <button
            className="p-2 text-foreground"
            onClick={() => setMenuOpen(!menuOpen)}
            aria-label="Toggle menu"
          >
            {menuOpen ? <X className="w-5 h-5" /> : <Menu className="w-5 h-5" />}
          </button>
        </div>
      </div>

      {/* Mobile Menu Dropdown */}
      {menuOpen && (
        <div className="md:hidden border-t border-border/40 bg-background/95 backdrop-blur-md">
          <div className="container mx-auto px-4 py-3 flex flex-col gap-1">
            {isSignedIn ? (
              <>
                <a
                  href="#"
                  className="text-sm font-medium text-muted-foreground hover:text-primary hover:bg-muted/50 py-2.5 px-3 rounded-lg transition-colors"
                  onClick={() => setMenuOpen(false)}
                >
                  Gallery
                </a>
                <a
                  href="#"
                  className="text-sm font-medium text-muted-foreground hover:text-primary hover:bg-muted/50 py-2.5 px-3 rounded-lg transition-colors"
                  onClick={() => setMenuOpen(false)}
                >
                  Care Guide
                </a>
                <a
                  href="#"
                  className="text-sm font-medium text-muted-foreground hover:text-primary hover:bg-muted/50 py-2.5 px-3 rounded-lg transition-colors"
                  onClick={() => setMenuOpen(false)}
                >
                  About
                </a>
              </>
            ) : (
              <div className="text-sm text-muted-foreground py-2.5 px-3">
                Sign in to access gallery, care guides, and settings.
              </div>
            )}
          </div>
        </div>
      )}
    </nav>
  );
}
