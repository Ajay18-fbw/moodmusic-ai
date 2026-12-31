import { useInfiniteQuery, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import {
  apiGet,
  apiPatch,
  apiPost,
  apiSend,
  type Checkin,
  type CheckinChange,
  type CheckinOptions,
  type CheckinRequest,
  type CheckinsResponse,
} from "../../api/client";

const CHECKINS_KEY = ["checkins"];

export function useCheckins() {
  return useInfiniteQuery({
    queryKey: CHECKINS_KEY,
    queryFn: ({ pageParam, signal }) =>
      apiGet<CheckinsResponse>(pageParam ? `/mood-checkins?cursor=${pageParam}` : "/mood-checkins", { signal }),
    initialPageParam: null as string | null,
    getNextPageParam: (page) => page.next_cursor,
  });
}

export function useCheckinOptions(isEnabled: boolean) {
  return useQuery({
    queryKey: ["checkin-options"],
    queryFn: () => apiGet<CheckinOptions>("/mood-checkins/options"),
    enabled: isEnabled,
    staleTime: Infinity,
  });
}

/** Every change reloads the list, so that it always shows what is really stored. */
function useCheckinMutation<Input, Output>(mutationFn: (input: Input) => Promise<Output>) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn,
    onSuccess: () => queryClient.invalidateQueries({ queryKey: CHECKINS_KEY }),
  });
}

export const useAddCheckin = () =>
  useCheckinMutation((body: CheckinRequest) => apiPost<Checkin>("/mood-checkins", body));

export const useChangeCheckin = (id: string) =>
  useCheckinMutation((body: CheckinChange) => apiPatch<Checkin>(`/mood-checkins/${id}`, body));

export const useDeleteCheckin = () =>
  useCheckinMutation((id: string) => apiSend("DELETE", `/mood-checkins/${id}`));

export const useDeleteAllCheckins = () => useCheckinMutation<void, void>(() => apiSend("DELETE", "/me/wellbeing"));
