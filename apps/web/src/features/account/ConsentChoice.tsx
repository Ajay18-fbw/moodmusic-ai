import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { apiGet, apiPut, type ConsentResponse, type ConsentsResponse } from "../../api/client";
import { formatDate } from "../songs/format";
import { type ConsentPurpose, CONSENTS } from "./consents";
import { ConsentSwitch } from "./ConsentSwitch";
import { FormError } from "./FormParts";

const QUERY_KEY = ["consents"];

export function useConsents() {
  return useQuery({ queryKey: QUERY_KEY, queryFn: () => apiGet<ConsentsResponse>("/me/consents") });
}

/** One privacy choice of the signed-in user. A change is saved at once. */
export function ConsentChoice({ purpose, answers }: { purpose: ConsentPurpose; answers: ConsentsResponse }) {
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
  const texts = CONSENTS.find((consent) => consent.purpose === purpose);
  const answer = answers.consents.find((consent) => consent.purpose === purpose);
  if (!texts) return null;
  return (
    <div className="flex flex-col gap-2">
      <ConsentSwitch
        label={texts.label}
        explanation={texts.explanation}
        isOn={change.isPending ? change.variables : (answer?.granted ?? false)}
        isBusy={change.isPending}
        onChange={(granted) => change.mutate(granted)}
      />
      <p role="status" className="text-sm empty:hidden">
        {answer?.delete_after &&
          `Any check-ins you saved will be deleted after ${formatDate(answer.delete_after)}. To keep them, turn this on again before then.`}
      </p>
      <FormError>{change.isError && "This change was not saved. Try again."}</FormError>
    </div>
  );
}
