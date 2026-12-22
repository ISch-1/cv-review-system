"use client";

import {
  Briefcase,
  ChevronsUpDown,
  FileStack,
  Inbox,
  ListOrdered,
  LogOut,
  Menu,
  PanelLeftClose,
  PanelLeftOpen,
  Search,
  UserRound,
} from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { toast } from "sonner";
import { useQueryClient } from "@tanstack/react-query";
import { api } from "@/lib/api-client";
import { useActiveTemplate, useMe, useQueue } from "@/lib/queries";
import type { User } from "@/lib/types";
import { cn } from "@/lib/utils";
import { CommandMenu } from "./command-menu";
import { Logo, Monogram } from "./logo";
import { Button } from "./ui/button";
import {
  Dialog,
  DialogTrigger,
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
  SheetContent,
} from "./ui/overlays";
import { Kbd, Skeleton } from "./ui/primitives";

interface NavItem {
  href: string;
  label: string;
  icon: React.ComponentType<{ className?: string }>;
  match: (path: string) => boolean;
  badge?: number;
}

function useNav(user: User): NavItem[] {
  const { data: queue } = useQueue();
  return [
    { href: "/", label: "Overview", icon: Inbox, match: (p) => p === "/" },
    {
      href: "/positions",
      label: "Positions",
      icon: Briefcase,
      match: (p) => p.startsWith("/positions") || p.startsWith("/candidates"),
    },
    { href: "/queue", label: "Queue", icon: ListOrdered, match: (p) => p.startsWith("/queue"), badge: queue?.total },
    ...(user.role === "manager"
      ? [{ href: "/templates", label: "Templates", icon: FileStack, match: (p: string) => p.startsWith("/templates") }]
      : []),
  ];
}

export function AppShell({ children }: { children: React.ReactNode }) {
  const router = useRouter();
  const { data: user, isError, isPending } = useMe();

  useEffect(() => {
    if (isError) router.replace("/login");
  }, [isError, router]);

  useEffect(() => {
    const onExpired = () => {
      toast.error("Your session has ended", { description: "Sign in again to continue." });
      router.replace("/login");
    };
    window.addEventListener("session-expired", onExpired);
    return () => window.removeEventListener("session-expired", onExpired);
  }, [router]);

  const rail = useRail();

  if (isPending || !user) return <ShellSkeleton />;

  return (
    <div className={cn("min-h-screen lg:grid", rail.pinned ? "lg:grid-cols-[240px_minmax(0,1fr)]" : "lg:grid-cols-[64px_minmax(0,1fr)]")}>
      {/* The column keeps its place in the layout; the navigation itself is fixed and, when not
          pinned, unfolds over the page while the pointer or keyboard focus is in it. */}
      <div className="hidden lg:block" aria-hidden />
      <aside
        {...rail.handlers}
        data-expanded={rail.expanded}
        className={cn(
          "group/rail fixed inset-y-0 left-0 z-40 hidden overflow-hidden bg-sidebar text-sidebar-foreground transition-[width,box-shadow] duration-200 ease-[cubic-bezier(0.16,1,0.3,1)] lg:flex lg:flex-col",
          rail.expanded ? "w-60" : "w-16",
          rail.expanded && !rail.pinned && "shadow-lg",
        )}
      >
        <SidebarContent user={user} expanded={rail.expanded} pinned={rail.pinned} onTogglePin={rail.togglePin} />
      </aside>
      <div className="min-w-0">
        <TopBar user={user} />
        <main id="main" className="mx-auto w-full max-w-[1280px] px-4 py-6 sm:px-6 lg:px-12 lg:py-10">
          {children}
        </main>
      </div>
    </div>
  );
}

/**
 * The navigation folds to a rail of icons and unfolds when the pointer rests on it (or keyboard
 * focus enters it). It can be pinned open; the choice is remembered on this computer.
 */
function useRail() {
  const [pinned, setPinned] = useState(false);
  const [hover, setHover] = useState(false);
  const [focus, setFocus] = useState(false);
  const timer = useRef<number | undefined>(undefined);

  useEffect(() => {
    setPinned(localStorage.getItem("nav-pinned") === "1");
  }, []);

  function later(open: boolean, ms: number) {
    window.clearTimeout(timer.current);
    timer.current = window.setTimeout(() => setHover(open), ms);
  }

  return {
    pinned,
    expanded: pinned || hover || focus,
    togglePin() {
      setPinned((p) => {
        localStorage.setItem("nav-pinned", p ? "0" : "1");
        return !p;
      });
      setHover(false);
    },
    handlers: {
      // A short delay, so crossing the rail on the way to the page does not open it.
      onMouseEnter: () => later(true, 120),
      onMouseLeave: () => later(false, 220),
      onFocus: (e: React.FocusEvent) => {
        if (e.target.matches(":focus-visible")) setFocus(true);
      },
      onBlur: (e: React.FocusEvent<HTMLElement>) => {
        if (!e.currentTarget.contains(e.relatedTarget as Node | null)) setFocus(false);
      },
    },
  };
}

function SidebarContent({
  user,
  onNavigate,
  expanded = true,
  pinned,
  onTogglePin,
}: {
  user: User;
  onNavigate?: () => void;
  expanded?: boolean;
  pinned?: boolean;
  onTogglePin?: () => void;
}) {
  const pathname = usePathname();
  const nav = useNav(user);
  const { data: active } = useActiveTemplate();
  /** Text that only shows when the navigation is unfolded. */
  const label = cn("whitespace-nowrap transition-opacity duration-150", expanded ? "opacity-100 delay-75" : "opacity-0");
  return (
    <div className="flex h-full w-60 flex-col bg-sidebar text-sidebar-foreground">
      <div className="relative h-[6.5rem] px-5 pt-6">
        <Link
          href="/"
          onClick={onNavigate}
          className="block rounded-sm outline-offset-4"
          aria-label="CV Review, overview"
        >
          <span className={cn("absolute top-6 left-4 transition-opacity duration-150", expanded ? "opacity-0" : "opacity-100")}>
            <Monogram />
          </span>
          <span className={cn("block", label)}>
            <Logo onDark />
          </span>
        </Link>
        <p className={cn("mt-3 text-caption text-sidebar-muted", label)}>Candidate reports</p>
        {onTogglePin && (
          <button
            type="button"
            onClick={onTogglePin}
            aria-pressed={pinned}
            aria-label={pinned ? "Let the navigation fold away" : "Keep the navigation open"}
            title={pinned ? "Let it fold away" : "Keep it open"}
            className={cn(
              "absolute top-5 right-3 rounded-md p-1.5 text-sidebar-muted hover:bg-sidebar-hover hover:text-sidebar-foreground",
              label,
              !expanded && "pointer-events-none",
            )}
          >
            {pinned ? <PanelLeftClose className="size-4" /> : <PanelLeftOpen className="size-4" />}
          </button>
        )}
      </div>
      <nav aria-label="Main" className="flex-1 space-y-0.5 px-3">
        {nav.map(({ href, label, icon: Icon, match, badge }) => {
          const active = match(pathname);
          return (
            <Link
              key={href}
              href={href}
              onClick={onNavigate}
              aria-current={active ? "page" : undefined}
              title={expanded ? undefined : label}
              className={cn(
                "group relative flex h-10 items-center gap-3 rounded-md px-3 text-body font-semibold transition-colors",
                active
                  ? "bg-sidebar-active text-sidebar-foreground"
                  : "text-sidebar-muted hover:bg-sidebar-hover hover:text-sidebar-foreground",
              )}
            >
              <Icon className={cn("size-4 shrink-0", active ? "text-brass" : "text-sidebar-muted group-hover:text-sidebar-foreground")} />
              <span className={cn("flex-1", labelClass(expanded))}>{label}</span>
              {!!badge && (
                <span
                  className={cn(
                    "tabular text-caption font-bold text-brass",
                    !expanded && "absolute top-1 right-1.5 text-[0.6875rem] leading-none",
                  )}
                  aria-label={`${badge} in the queue`}
                >
                  {badge}
                </span>
              )}
            </Link>
          );
        })}
      </nav>
      <div className="space-y-2 border-t border-sidebar-border p-3">
        {active && (
          <p className={cn("h-6 px-1 py-1 text-caption text-sidebar-muted", label)}>
            Template in use:{" "}
            {user.role === "manager" ? (
              <Link
                href={`/templates/${active.id}`}
                onClick={onNavigate}
                tabIndex={expanded ? undefined : -1}
                className="font-semibold text-sidebar-foreground hover:underline"
              >
                version {active.number}
              </Link>
            ) : (
              <span className="font-semibold text-sidebar-foreground">version {active.number}</span>
            )}
          </p>
        )}
        <UserMenu user={user} expanded={expanded} />
      </div>
    </div>
  );
}

function labelClass(expanded: boolean) {
  return cn("whitespace-nowrap transition-opacity duration-150", expanded ? "opacity-100 delay-75" : "opacity-0");
}

function UserMenu({ user, expanded }: { user: User; expanded: boolean }) {
  const router = useRouter();
  const qc = useQueryClient();
  async function signOut() {
    await api.post("/auth/logout");
    qc.clear();
    router.replace("/login");
  }
  const initials = user.name
    .split(" ")
    .map((w) => w[0])
    .slice(0, 2)
    .join("")
    .toUpperCase();
  return (
    <DropdownMenu>
      <DropdownMenuTrigger
        aria-label={`${user.name}, account menu`}
        className="flex w-full items-center gap-3 rounded-md p-1 text-left transition-colors hover:bg-sidebar-hover"
      >
        <span className="grid size-8 shrink-0 place-items-center rounded-full border border-brass/70 font-serif text-caption font-bold text-brass">
          {initials}
        </span>
        <span className={cn("min-w-0 flex-1", labelClass(expanded))}>
          <span className="block truncate text-small font-semibold">{user.name}</span>
          <span className="block text-caption capitalize text-sidebar-muted">{user.role}</span>
        </span>
        <ChevronsUpDown className={cn("size-4 shrink-0 text-sidebar-muted", labelClass(expanded))} />
      </DropdownMenuTrigger>
      <DropdownMenuContent align="start" className="w-56">
        <DropdownMenuLabel>{user.email}</DropdownMenuLabel>
        <DropdownMenuItem onSelect={() => router.push("/profile")}>
          <UserRound /> Profile
        </DropdownMenuItem>
        <DropdownMenuSeparator />
        <DropdownMenuItem onSelect={signOut}>
          <LogOut /> Sign out
        </DropdownMenuItem>
      </DropdownMenuContent>
    </DropdownMenu>
  );
}

function TopBar({ user }: { user: User }) {
  const [menuOpen, setMenuOpen] = useState(false);
  const [commandOpen, setCommandOpen] = useState(false);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setCommandOpen((o) => !o);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  return (
    <header className="sticky top-0 z-30 flex h-14 items-center gap-3 border-b bg-canvas px-4 sm:px-6 lg:px-12">
      <a href="#main" className="sr-only focus:not-sr-only focus:absolute focus:left-2 focus:top-2 focus:rounded focus:bg-background focus:px-3 focus:py-2">
        Skip to content
      </a>
      <Dialog open={menuOpen} onOpenChange={setMenuOpen}>
        <DialogTrigger asChild>
          <Button variant="ghost" size="icon-sm" className="lg:hidden" aria-label="Open navigation">
            <Menu />
          </Button>
        </DialogTrigger>
        <SheetContent side="left" title="Navigation" bare className="w-72 border-sidebar-border bg-sidebar text-sidebar-foreground">
          <SidebarContent user={user} onNavigate={() => setMenuOpen(false)} />
        </SheetContent>
      </Dialog>
      <div className="lg:hidden">
        <Logo compact />
      </div>
      <button
        onClick={() => setCommandOpen(true)}
        className="ml-auto flex h-9 w-full max-w-xs items-center gap-2 rounded-md border bg-background px-3 text-small text-muted-foreground transition-colors hover:border-border-strong lg:ml-0"
      >
        <Search className="size-4" />
        <span className="flex-1 text-left">Search or go to…</span>
        <span className="hidden gap-0.5 sm:flex">
          <Kbd>Ctrl</Kbd>
          <Kbd>K</Kbd>
        </span>
      </button>
      <CommandMenu open={commandOpen} onOpenChange={setCommandOpen} user={user} />
    </header>
  );
}

function ShellSkeleton() {
  return (
    <div className="min-h-screen lg:grid lg:grid-cols-[64px_minmax(0,1fr)]" aria-busy>
      <div className="hidden bg-sidebar lg:block" />
      <div className="p-10">
        <Skeleton className="h-7 w-56" />
        <Skeleton className="mt-3 h-4 w-80" />
        <div className="mt-8 grid gap-4 sm:grid-cols-3">
          {[0, 1, 2].map((i) => (
            <Skeleton key={i} className="h-24" />
          ))}
        </div>
      </div>
    </div>
  );
}

export function useIsManager() {
  const { data } = useMe();
  return data?.role === "manager";
}
