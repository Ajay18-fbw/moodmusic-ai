import { useQuery } from "@tanstack/react-query";

import { apiGet, type VersionResponse } from "./client";

/** Live build information from the API (real data, never a placeholder). */
export function useApiVersion() {
  return useQuery({
    queryKey: ["api", "version"],
    queryFn: ({ signal }) => apiGet<VersionResponse>("/version", { signal }),
    retry: false,
    staleTime: 60_000,
  });
}
