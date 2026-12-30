import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { apiGet, apiPut, type ConsentResponse, type ConsentsResponse } from "../../api/client";
import { CONSENTS } from "./consents";
import { ConsentSwitch } from "./ConsentSwitch";
import { FormError } from "./FormParts";

const QUERY_KEY = ["consents"];

export function PrivacyChoices() {
  const current = useQuery({ queryKey: QUERY_KEY, queryFn: () => apiGet<ConsentsResponse>("/me/consents") });
  return (
    <div className="flex flex-col gap-4">
      <h3 className="font-medium">Privacy choices</h3>
      {current.isPending && <p className="text-fg-muted">Loading your choices…</p>}
      {current.isError && (
        <p className="text-fg-muted">Your choices could not be loaded. Reload the page to try again.</p>
      )}
      {current.isSuccess &&
        CONSENTS.map((consent) => {
          const answer = current.data.consents.find(({ purpose }) => purpose === consent.purpose);
          return <Choice key={consent.purpose} {...consent} isOn={answer?.granted ?? false} />;
        })}
      <p className="text-sm text-fg-muted">
        Check-ins, patterns and suggestions are not built yet. Your choices count from the day they arrive.
      </p>
    </div>
  );
}

function Choice({ purpose, isOn, ...texts }: (typeof CONSENTS)[number] & { isOn: boolean }) {
  const queryClient = useQueryClient();
  const change = useMutation({
    mutationFn: (granted: boolean) => apiPut<ConsentResponse>(`/me/consents/${purpose}`, { granted }),
    onSuccess: (saved) =>
      queryClient.setQueryData<ConsentsResponse>(
        QUERY_KEY,
        (old) =>
          old && { ...old, consents: old.consents.map((consent) => (consent.purpose === purpose ? saved : consent)) },
      ),
  });
  return (
    <div className="flex flex-col gap-1">
      <ConsentSwitch
        {...texts}
        isOn={change.isPending ? change.variables : isOn}
        isBusy={change.isPending}
        onChange={(granted) => change.mutate(granted)}
      />
      <FormError>{change.isError && "This change was not saved. Try again."}</FormError>
    </div>
  );
}
