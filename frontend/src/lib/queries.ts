"use client";

// Server state: every API resource as a TanStack Query hook. Lists of work in progress
// refetch on an interval while something is being prepared, and stop when idle.

import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "./api-client";
import type {
  CandidateDetail,
  CandidateHit,
  PositionDetail,
  PositionSummary,
  Queue,
  Template,
  TemplateDetail,
  TemplateTrial,
  TrialCandidate,
  User,
} from "./types";

export const keys = {
  me: ["me"] as const,
  positions: ["positions"] as const,
  position: (id: number | string) => ["positions", String(id)] as const,
  candidate: (id: number | string) => ["candidates", String(id)] as const,
  queue: ["queue"] as const,
  templates: ["templates"] as const,
  activeTemplate: ["templates", "active"] as const,
  template: (id: number | string) => ["templates", String(id)] as const,
};

const busy = (s?: string | null) => s === "queued" || s === "processing";

export function useMe() {
  return useQuery({ queryKey: keys.me, queryFn: () => api.get<User>("/auth/me"), retry: false, staleTime: 5 * 60_000 });
}

export function usePositions() {
  return useQuery({
    queryKey: keys.positions,
    queryFn: () => api.get<PositionSummary[]>("/positions"),
    refetchInterval: (q) => (q.state.data?.some((p) => p.in_progress > 0) ? 4000 : false),
  });
}

export function usePosition(id: string) {
  return useQuery({
    queryKey: keys.position(id),
    queryFn: () => api.get<PositionDetail>(`/positions/${id}`),
    refetchInterval: (q) => (q.state.data?.candidate_list.some((c) => busy(c.report?.status)) ? 3000 : false),
  });
}

export function useCandidate(id: string) {
  return useQuery({
    queryKey: keys.candidate(id),
    queryFn: () => api.get<CandidateDetail>(`/candidates/${id}`),
    refetchInterval: (q) => (q.state.data?.reports.some((r) => busy(r.status)) ? 3000 : false),
  });
}

/** Candidates by name across the user's positions; `term` is already debounced. */
export function useCandidateSearch(term: string, enabled = true) {
  const q = term.trim();
  return useQuery({
    queryKey: ["search", "candidates", q],
    queryFn: () => api.get<CandidateHit[]>(`/search/candidates?q=${encodeURIComponent(q)}`),
    enabled: enabled && q.length >= 2,
    placeholderData: keepPreviousData,
    staleTime: 30_000,
  });
}

export function useQueue(enabled = true) {
  return useQuery({
    queryKey: keys.queue,
    queryFn: () => api.get<Queue>("/queue"),
    enabled,
    refetchInterval: (q) => (q.state.data?.total ? 4000 : 15000),
  });
}

export function useActiveTemplate() {
  return useQuery({ queryKey: keys.activeTemplate, queryFn: () => api.get<Template | null>("/templates/active") });
}

export function useTemplates(enabled = true) {
  return useQuery({
    queryKey: keys.templates,
    queryFn: () => api.get<Template[]>("/templates"),
    enabled,
    refetchInterval: (q) => (q.state.data?.some((t) => t.status === "analyzing") ? 4000 : false),
  });
}

/** The latest trial of a template; polled while it is being prepared. */
export function useTemplateTrial(id: number, enabled: boolean) {
  return useQuery({
    queryKey: ["templates", String(id), "trial"],
    queryFn: () => api.get<TemplateTrial | null>(`/templates/${id}/trial`),
    enabled,
    refetchInterval: (q) => (busy(q.state.data?.status) ? 3000 : false),
  });
}

export function useTrialCandidates(id: number, enabled: boolean) {
  return useQuery({
    queryKey: ["templates", String(id), "trial-candidates"],
    queryFn: () => api.get<TrialCandidate[]>(`/templates/${id}/trial-candidates`),
    enabled,
    staleTime: 60_000,
  });
}

export function useTemplate(id: string) {
  return useQuery({
    queryKey: keys.template(id),
    queryFn: () => api.get<TemplateDetail>(`/templates/${id}`),
    refetchInterval: (q) => (q.state.data?.status === "analyzing" ? 4000 : false),
  });
}

/** A mutation that refreshes everything it may have changed when it succeeds. */
export function useAction<TArgs, TResult>(fn: (args: TArgs) => Promise<TResult>) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: fn,
    onSuccess: () => qc.invalidateQueries(),
  });
}
