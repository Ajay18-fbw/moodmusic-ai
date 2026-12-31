import { type InfiniteData, useInfiniteQuery, useMutation, useQueryClient } from "@tanstack/react-query";

import { apiGet, apiSend, type HistoryResponse } from "../../api/client";

const HISTORY_KEY = ["history"];

export interface HistoryFilter {
  outcome: "" | "completed" | "skipped";
  /** Local days as YYYY-MM-DD, both included. Empty means no limit. */
  fromDay: string;
  toDay: string;
}

/** The start of a local day, `daysLater` days after the given one. */
function startOfDay(day: string, daysLater = 0): string | null {
  const [year, month, date] = day.split("-").map(Number);
  if (!year || !month || !date) return null;
  const start = new Date(year, month - 1, date + daysLater);
  return Number.isNaN(start.getTime()) ? null : start.toISOString();
}

export function historyPath(filter: HistoryFilter, cursor: string | null): string {
  const search = new URLSearchParams();
  const wanted = {
    filter: filter.outcome,
    from: startOfDay(filter.fromDay),
    to: startOfDay(filter.toDay, 1),
    cursor,
  };
  for (const [name, value] of Object.entries(wanted)) if (value) search.set(name, value);
  return search.size > 0 ? `/me/history?${search}` : "/me/history";
}

export function useHistory(filter: HistoryFilter) {
  return useInfiniteQuery({
    queryKey: [...HISTORY_KEY, filter],
    queryFn: ({ pageParam, signal }) => apiGet<HistoryResponse>(historyPath(filter, pageParam), { signal }),
    initialPageParam: null as string | null,
    getNextPageParam: (page) => page.next_cursor,
    staleTime: 0, // Something was probably played since the last visit.
  });
}

export function useDeleteEntry() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (id: number) => apiSend("DELETE", `/me/history/${id}`),
    onSuccess: (_, id) =>
      queryClient.setQueriesData<InfiniteData<HistoryResponse>>(
        { queryKey: HISTORY_KEY },
        (old) =>
          old && {
            ...old,
            pages: old.pages.map((page) => ({ ...page, items: page.items.filter((item) => item.id !== id) })),
          },
      ),
  });
}

export function useDeleteHistory() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: () => apiSend("DELETE", "/me/history"),
    onSuccess: () => queryClient.resetQueries({ queryKey: HISTORY_KEY }),
  });
}
