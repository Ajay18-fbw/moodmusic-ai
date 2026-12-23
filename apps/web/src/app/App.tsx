import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { BrowserRouter } from "react-router";

import { onUserChange } from "../features/account/session";
import { AppRoutes } from "./routes";

export function createQueryClient() {
  return new QueryClient({
    defaultOptions: {
      queries: { retry: 1, refetchOnWindowFocus: false, staleTime: 30_000 },
    },
  });
}

export function App() {
  const [queryClient] = useState(createQueryClient);
  // Answers can depend on who asks, so nothing is kept from one user to the next.
  useEffect(() => onUserChange(() => void queryClient.resetQueries()), [queryClient]);
  return (
    <QueryClientProvider client={queryClient}>
      <BrowserRouter>
        <AppRoutes />
      </BrowserRouter>
    </QueryClientProvider>
  );
}
