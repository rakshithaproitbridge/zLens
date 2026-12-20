import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import type { DateRange } from "../lib/dateRange";
import { ApiError, api } from "./client";
import type {
  Breakdown,
  CustomEvents,
  Dimension,
  Funnel,
  Pages,
  Scroll,
  Site,
  Summary,
  Timeseries,
  User,
} from "./types";

// ----------------------------------------------------------------------------- auth

export function useMe() {
  return useQuery({
    queryKey: ["me"],
    queryFn: async () => {
      try {
        return await api<User>("/api/auth/me");
      } catch (err) {
        if (err instanceof ApiError && err.status === 401) return null; // logged out
        throw err;
      }
    },
    staleTime: 5 * 60_000,
  });
}

export function useLogin() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: { email: string; password: string }) =>
      api<User>("/api/auth/login", { method: "POST", body }),
    onSuccess: (user) => {
      qc.clear(); // never show a previous user's cached data
      qc.setQueryData(["me"], user);
    },
  });
}

export function useSignup() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: { email: string; password: string }) =>
      api<User>("/api/auth/signup", { method: "POST", body }),
    onSuccess: (user) => {
      qc.clear();
      qc.setQueryData(["me"], user);
    },
  });
}

export function useLogout() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: () => api<void>("/api/auth/logout", { method: "POST" }),
    onSettled: () => {
      qc.clear();
      qc.setQueryData(["me"], null);
    },
  });
}

// ----------------------------------------------------------------------------- sites

export function useSites() {
  return useQuery({
    queryKey: ["sites"],
    queryFn: () => api<Site[]>("/api/sites"),
    refetchInterval: 60_000, // keeps the "receiving data" status fresh
  });
}

export function useSite(siteId: string | undefined) {
  return useQuery({
    queryKey: ["site", siteId],
    queryFn: () => api<Site>(`/api/sites/${siteId}`),
    enabled: Boolean(siteId),
    refetchInterval: 60_000,
  });
}

export function useCreateSite() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: { name: string; domain: string }) =>
      api<Site>("/api/sites", { method: "POST", body }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["sites"] }),
  });
}

export function useUpdateSite(siteId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: { name?: string; domain?: string }) =>
      api<Site>(`/api/sites/${siteId}`, { method: "PATCH", body }),
    onSuccess: (site) => {
      qc.setQueryData(["site", siteId], site);
      qc.invalidateQueries({ queryKey: ["sites"] });
    },
  });
}

export function useDeleteSite(siteId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: () => api<void>(`/api/sites/${siteId}`, { method: "DELETE" }),
    onSuccess: () => {
      qc.removeQueries({ queryKey: ["site", siteId] });
      qc.removeQueries({ queryKey: ["stats", siteId] });
      qc.invalidateQueries({ queryKey: ["sites"] });
    },
  });
}

export function useCreateDemoSite() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: () => api<Site>("/api/sites/demo", { method: "POST" }),
    onSuccess: (site) => {
      qc.invalidateQueries({ queryKey: ["sites"] });
      qc.invalidateQueries({ queryKey: ["stats", site.id] });
    },
  });
}

// ----------------------------------------------------------------------------- stats

function rangeQuery(range: DateRange, extra: Record<string, string> = {}): string {
  const params = new URLSearchParams({ from: range.from, to: range.to, tz: range.tz, ...extra });
  return params.toString();
}

/**
 * Shared options for every stats query; refreshes every minute.
 *
 * While a new date range or tab loads, the previous result stays on screen (dimmed) so the
 * layout doesn't jump. That previous result is reused ONLY if it belongs to the same
 * website: after switching sites, the panels show their loading state instead of the other
 * site's numbers. (queryKey[1] is the site id, see the key below.)
 */
function statsQuery<T>(siteId: string, endpoint: string, range: DateRange, extra?: Record<string, string>) {
  return {
    queryKey: ["stats", siteId, endpoint, range.from, range.to, range.tz, extra ?? {}],
    queryFn: ({ signal }: { signal: AbortSignal }) =>
      api<T>(`/api/sites/${siteId}/stats/${endpoint}?${rangeQuery(range, extra)}`, { signal }),
    placeholderData: (previousData: T | undefined, previousQuery?: { queryKey: readonly unknown[] }) =>
      previousQuery?.queryKey[1] === siteId ? keepPreviousData(previousData) : undefined,
    refetchInterval: 60_000,
  };
}

export const useSummary = (siteId: string, range: DateRange) =>
  useQuery(statsQuery<Summary>(siteId, "summary", range));

export const useTimeseries = (siteId: string, range: DateRange) =>
  useQuery(statsQuery<Timeseries>(siteId, "timeseries", range));

export const useBreakdown = (siteId: string, range: DateRange, dimension: Dimension, limit = 10) =>
  useQuery(statsQuery<Breakdown>(siteId, "breakdown", range, { dimension, limit: String(limit) }));

export const usePages = (siteId: string, range: DateRange) =>
  useQuery(statsQuery<Pages>(siteId, "pages", range, { limit: "20" }));

export const useScroll = (siteId: string, range: DateRange) =>
  useQuery(statsQuery<Scroll>(siteId, "scroll", range));

export const useCustomEvents = (siteId: string, range: DateRange) =>
  useQuery(statsQuery<CustomEvents>(siteId, "events", range));

export const useFunnel = (siteId: string, range: DateRange, steps: string[]) =>
  useQuery(statsQuery<Funnel>(siteId, "funnel", range, { steps: steps.join(",") }));
