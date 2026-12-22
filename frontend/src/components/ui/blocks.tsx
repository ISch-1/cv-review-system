"use client";

import { AlertTriangle, CircleAlert, Info } from "lucide-react";
import Link from "next/link";
import { createContext, useCallback, useContext, useState } from "react";
import { cn } from "@/lib/utils";
import { Button } from "./button";
import { Dialog, DialogContent, DialogFooter } from "./overlays";

/* --------------------------------------------------------------------- page header */

export function PageHeader({
  title,
  description,
  actions,
  breadcrumbs,
  meta,
}: {
  title: React.ReactNode;
  description?: React.ReactNode;
  actions?: React.ReactNode;
  breadcrumbs?: { label: string; href?: string }[];
  meta?: React.ReactNode;
}) {
  return (
    <header className="mb-8">
      {breadcrumbs && (
        <nav aria-label="Breadcrumb" className="mb-2">
          <ol className="flex flex-wrap items-center gap-1.5 text-small text-muted-foreground">
            {breadcrumbs.map((b, i) => (
              <li key={b.label} className="flex items-center gap-1.5">
                {i > 0 && <span aria-hidden className="text-muted-foreground">/</span>}
                {b.href ? (
                  <Link href={b.href} className="underline-offset-4 hover:text-foreground hover:underline">
                    {b.label}
                  </Link>
                ) : (
                  <span aria-current="page" className="text-foreground">
                    {b.label}
                  </span>
                )}
              </li>
            ))}
          </ol>
        </nav>
      )}
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div className="min-w-0">
          <h1 className="font-serif text-title text-primary">{title}</h1>
          {description && <p className="mt-1.5 max-w-2xl text-body text-muted-foreground">{description}</p>}
          {meta && <div className="mt-2 flex flex-wrap items-center gap-x-4 gap-y-1.5 text-small text-muted-foreground">{meta}</div>}
        </div>
        {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
      </div>
    </header>
  );
}

/* --------------------------------------------------------------------- empty state */

export function EmptyState({
  icon: Icon,
  title,
  description,
  action,
  className,
}: {
  icon: React.ComponentType<{ className?: string }>;
  title: string;
  description?: React.ReactNode;
  action?: React.ReactNode;
  className?: string;
}) {
  return (
    <div className={cn("flex flex-col items-center px-6 py-12 text-center", className)}>
      <Icon className="mb-3 size-6 text-subtle-foreground" aria-hidden />
      <p className="font-serif text-section text-primary">{title}</p>
      {description && <p className="mt-1 max-w-sm text-small text-muted-foreground">{description}</p>}
      {action && <div className="mt-5">{action}</div>}
    </div>
  );
}

/* -------------------------------------------------------------------------- callout */

const calloutTone = {
  info: ["border-info/20 bg-info-soft text-foreground", Info, "text-info"],
  warning: ["border-warning/30 bg-warning-soft text-foreground", AlertTriangle, "text-warning"],
  danger: ["border-danger/20 bg-danger-soft text-foreground", CircleAlert, "text-danger"],
} as const;

export function Callout({
  tone = "info",
  title,
  children,
  action,
}: {
  tone?: keyof typeof calloutTone;
  title?: React.ReactNode;
  children?: React.ReactNode;
  action?: React.ReactNode;
}) {
  const [cls, Icon, iconCls] = calloutTone[tone];
  return (
    <div role={tone === "danger" ? "alert" : "status"} className={cn("flex gap-3 rounded-lg border px-4 py-3", cls)}>
      <Icon className={cn("mt-0.5 size-4 shrink-0", iconCls)} aria-hidden />
      <div className="min-w-0 flex-1 text-small">
        {title && <p className="font-medium">{title}</p>}
        {children && <div className={cn(title && "mt-0.5", "text-muted-foreground")}>{children}</div>}
      </div>
      {action && <div className="shrink-0 self-center">{action}</div>}
    </div>
  );
}

/* ---------------------------------------------------------------- confirm (hook) */

interface ConfirmOptions {
  title: string;
  description?: React.ReactNode;
  details?: React.ReactNode;
  confirmLabel?: string;
  tone?: "primary" | "danger";
}

const ConfirmContext = createContext<((o: ConfirmOptions) => Promise<boolean>) | null>(null);

/** `const confirm = useConfirm(); if (await confirm({...})) ...` — an accessible dialog. */
export function ConfirmProvider({ children }: { children: React.ReactNode }) {
  const [state, setState] = useState<(ConfirmOptions & { resolve: (v: boolean) => void }) | null>(null);
  const confirm = useCallback(
    (o: ConfirmOptions) => new Promise<boolean>((resolve) => setState({ ...o, resolve })),
    [],
  );
  const close = (v: boolean) => {
    state?.resolve(v);
    setState(null);
  };
  return (
    <ConfirmContext.Provider value={confirm}>
      {children}
      <Dialog open={!!state} onOpenChange={(open) => !open && close(false)}>
        {state && (
          <DialogContent title={state.title} description={state.description} hideClose>
            {state.details && <div className="mb-5 text-small">{state.details}</div>}
            <DialogFooter className="mt-0">
              <Button onClick={() => close(false)}>Cancel</Button>
              <Button variant={state.tone === "danger" ? "danger" : "primary"} onClick={() => close(true)} autoFocus>
                {state.confirmLabel ?? "Confirm"}
              </Button>
            </DialogFooter>
          </DialogContent>
        )}
      </Dialog>
    </ConfirmContext.Provider>
  );
}

export function useConfirm() {
  const ctx = useContext(ConfirmContext);
  if (!ctx) throw new Error("useConfirm outside ConfirmProvider");
  return ctx;
}
