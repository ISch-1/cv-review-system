"use client";

import { useQueryClient } from "@tanstack/react-query";
import { api } from "@/lib/api-client";
import { keys, useActiveTemplate, usePositions } from "@/lib/queries";
import type { TemplateDetail } from "@/lib/types";
import { plural } from "@/lib/utils";
import { useConfirm } from "./ui/blocks";

/**
 * The confirmation before a template version is put in use, with the figures a manager needs:
 * what changes in the data asked for, and which existing reports it leaves on another version.
 */
export function useActivationConfirm() {
  const confirm = useConfirm();
  const qc = useQueryClient();
  const { data: positions } = usePositions();
  const { data: active } = useActiveTemplate();

  return async function confirmActivation({
    templateId,
    number,
    confirmFirst,
  }: {
    templateId: number;
    number: number | null;
    /** The template is still under review: confirming also numbers it. */
    confirmFirst?: boolean;
  }) {
    let detail: TemplateDetail | undefined;
    try {
      detail = await qc.fetchQuery({ queryKey: keys.template(templateId), queryFn: () => api.get<TemplateDetail>(`/templates/${templateId}`) });
    } catch {
      detail = undefined;
    }
    const withReady = (positions ?? []).filter((p) => p.ready > 0);
    const readyReports = withReady.reduce((n, p) => n + p.ready, 0);
    const changes = detail?.changes;
    const name = number ? `version ${number}` : "this template";

    return confirm({
      title: confirmFirst ? "Confirm and put this template in use?" : `Put ${name} in use?`,
      description: `Every new report will use ${name}${confirmFirst ? ", which becomes the next numbered version" : ""}. Reports already made are not changed.`,
      details: (
        <ul className="space-y-2">
          {changes && (
            <li>
              <span className="font-semibold">Data asked for: </span>
              {changes.added.length === 0 && changes.removed.length === 0
                ? `the same as version ${changes.compared_with}.`
                : `${changes.added.length} added, ${changes.removed.length} no longer in the report, compared with version ${changes.compared_with}.`}
            </li>
          )}
          {readyReports > 0 && (
            <li>
              <span className="font-semibold">Existing reports: </span>
              there are {plural(readyReports, "ready report")} in {plural(withReady.length, "position")}. Those made with another
              version keep it, and their positions will offer to generate them again.
            </li>
          )}
          {active && active.id !== templateId && (
            <li>
              <span className="font-semibold">Going back: </span>
              version {active.number} stays available and can be put back in use from Templates at any time.
            </li>
          )}
        </ul>
      ),
      confirmLabel: confirmFirst ? "Confirm and put in use" : "Put in use",
    });
  };
}
