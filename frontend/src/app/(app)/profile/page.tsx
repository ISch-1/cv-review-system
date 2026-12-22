"use client";

import { ShieldCheck } from "lucide-react";
import { PageHeader } from "@/components/ui/blocks";
import { Badge, Section } from "@/components/ui/primitives";
import { useMe } from "@/lib/queries";

const CAN: Record<string, string[]> = {
  reviewer: [
    "See and work on every position, whoever created it",
    "Create positions and upload candidates' CVs",
    "Follow report generation and download reports",
    "Upload an updated CV, generate a report again",
  ],
  manager: [
    "Everything a reviewer can do",
    "Upload, review, confirm and put templates in use",
    "Delete positions and candidate data",
  ],
};

export default function ProfilePage() {
  const { data: me } = useMe();
  if (!me) return null;
  return (
    <>
      <PageHeader title="Profile" description="Your account and what your role allows." />
      <div className="grid max-w-3xl gap-10">
        <Section id="account" title="Account">
          <dl className="grid gap-4 pt-4 sm:grid-cols-3">
            <div>
              <dt className="text-caption text-muted-foreground">Name</dt>
              <dd className="mt-0.5 font-semibold">{me.name}</dd>
            </div>
            <div>
              <dt className="text-caption text-muted-foreground">Email</dt>
              <dd className="mt-0.5 font-semibold">{me.email}</dd>
            </div>
            <div>
              <dt className="text-caption text-muted-foreground">Role</dt>
              <dd className="mt-1">
                <Badge tone="primary" className="capitalize">
                  <ShieldCheck /> {me.role}
                </Badge>
              </dd>
            </div>
          </dl>
        </Section>
        <Section id="permissions" title="What you can do" description="Permissions are enforced by the server, not only hidden in the interface.">
          <ul className="space-y-2 pt-3 text-small">
            {CAN[me.role].map((c) => (
              <li key={c} className="flex gap-2">
                <ShieldCheck className="mt-0.5 size-4 shrink-0 text-success" /> {c}
              </li>
            ))}
          </ul>
        </Section>
        <p className="text-caption text-muted-foreground">Passwords and accounts are managed by your administrator.</p>
      </div>
    </>
  );
}
