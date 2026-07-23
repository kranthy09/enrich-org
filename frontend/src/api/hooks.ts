import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { api, type EnrichmentResult, type Outcome, type ReasonCode, type RunRequest } from "./client";

export function useRuns() {
  return useQuery({
    queryKey: ["runs"],
    queryFn: api.listRuns,
    refetchInterval: 3000,
  });
}

export function useRun(runId: string | undefined) {
  return useQuery({
    queryKey: ["run", runId],
    queryFn: () => api.getRun(runId!),
    enabled: !!runId,
    refetchInterval: (query) => (query.state.data?.finished_at ? false : 1500),
  });
}

export function useRunDomains(
  runId: string | undefined,
  filters: { outcome?: Outcome; reason?: ReasonCode },
) {
  return useQuery({
    queryKey: ["run-domains", runId, filters],
    queryFn: () => api.getRunDomains(runId!, filters),
    enabled: !!runId,
    refetchInterval: 3000,
  });
}

/** Lazy on purpose: `enabled` should be false until the user actually opens a
 * row's detail panel — fetching every row's raw body up front would be a lot
 * of wasted disk reads for data nobody asked to see. */
export function useDomainRaw(runId: string | undefined, customerId: string | undefined, enabled: boolean) {
  return useQuery({
    queryKey: ["domain-raw", runId, customerId],
    queryFn: () => api.getDomainRaw(runId!, customerId!),
    enabled: enabled && !!runId && !!customerId,
    retry: false, // a 404 here (no raw body archived) is an expected, informative answer
    staleTime: Infinity, // the archived body never changes for a given (run, customer)
  });
}

/** Same lazy pattern as useDomainRaw — the trace re-runs L1/L3 server-side on
 * request, which is cheap but still real work, so it only happens when a
 * user actually asks "how did we get this result." */
export function useDomainTrace(runId: string | undefined, customerId: string | undefined, enabled: boolean) {
  return useQuery({
    queryKey: ["domain-trace", runId, customerId],
    queryFn: () => api.getDomainTrace(runId!, customerId!),
    enabled: enabled && !!runId && !!customerId,
    staleTime: Infinity, // the trace is a pure function of already-archived data
  });
}

export function useMetrics(runId: string | undefined) {
  return useQuery({
    queryKey: ["metrics", runId],
    queryFn: () => api.getMetrics(runId!),
    enabled: !!runId,
    refetchInterval: 2500,
  });
}

export function useHealth() {
  return useQuery({
    queryKey: ["health"],
    queryFn: api.getHealth,
    refetchInterval: 3000,
  });
}

export function useCreateRun() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (body: RunRequest) => api.createRun(body),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["runs"] });
    },
  });
}

/** Live-tails a run's SSE log stream. Not react-query — this is a genuine
 * open connection, not a request/response to cache. Replays whatever the
 * backend sends first (historical rows for a run that's already finished,
 * or the in-flight tail for one that's still running), then live events
 * until the "done" event or the run_id changes. */
export function useRunLogs(runId: string | undefined) {
  const [events, setEvents] = useState<EnrichmentResult[]>([]);
  const [done, setDone] = useState(false);
  const [reconnecting, setReconnecting] = useState(false);

  useEffect(() => {
    setEvents([]);
    setDone(false);
    setReconnecting(false);
    if (!runId) return;

    const source = new EventSource(api.logsUrl(runId));

    source.onopen = () => setReconnecting(false);

    source.onmessage = (msg) => {
      const parsed = JSON.parse(msg.data);
      if (parsed.type === "done") {
        setDone(true);
        source.close();
        return;
      }
      setEvents((prev) => [...prev, parsed as EnrichmentResult]);
    };

    // The backend always sends an explicit {"type":"done"} before closing
    // its end, and the handler above closes the connection itself on
    // receiving it — so onerror here means the connection dropped *before*
    // that, not a normal end-of-stream. The browser's EventSource retries
    // automatically in that case (readyState goes back to CONNECTING); only
    // a readyState of CLOSED means it gave up and this really is the end.
    source.onerror = () => {
      if (source.readyState === EventSource.CLOSED) {
        setDone(true);
      } else {
        setReconnecting(true);
      }
    };

    return () => source.close();
  }, [runId]);

  return { events, done, reconnecting };
}
