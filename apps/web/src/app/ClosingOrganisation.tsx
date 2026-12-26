/** What an admin sees instead of the app while their organisation is being deleted (E-7): when it goes, and the few
 * things the API still lets them do (`WHILE_DELETING` in its deps.py): take the deletion back, export the data, and
 * place or release a legal hold. Every other page would only be refused. */
import { QueryClient, QueryClientProvider, useQuery } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { apiFetch } from "../api/client";
import type { DeletionOut } from "../api/generated";
import { shouldRetry } from "../api/retry";
import { useMe } from "../api/session";
import { useT } from "../i18n";
import { LegalHolds, OrgData } from "../settings/OrgData";
import { DialogHost } from "../ui/dialog";

export function ClosingOrganisation({ children }: { children?: React.ReactNode }) {
  // it stands in front of the app (AuthGate), so outside the app's own providers
  const [client] = useState(() => new QueryClient({ defaultOptions: { queries: { refetchOnWindowFocus: false, retry: shouldRetry } } }));
  return (
    <QueryClientProvider client={client}>
      <DialogHost />
      <Closing>{children}</Closing>
    </QueryClientProvider>
  );
}

function Closing({ children }: { children?: React.ReactNode }) {
  const name = useMe((s) => s.me.org_names?.[s.me.org_id]) ?? "This organisation";
  const operator = useMe((s) => s.me.operator);
  const t = useT();
  // the query the card below reads and changes
  const deletion = useQuery({ queryKey: ["org-deletion"], queryFn: () => apiFetch<DeletionOut>("/org/deletion") });
  const open = deletion.data?.scheduled === false; // taken back, here or by another admin
  useEffect(() => { if (open) location.reload(); }, [open]);
  return (
    <main className="page">
      <h2>{name} is being deleted</h2>
      <p>
        Nobody can use it and its runs were stopped. Until it is deleted for good you can take the deletion back, export
        the data, or place a legal hold, which puts the deletion off until it is released.
      </p>
      {deletion.isError && <p role="alert" className="error-text">Could not read when it is deleted: {(deletion.error as Error).message}</p>}
      <div className="settings-content">
        <OrgData />
        <LegalHolds />
      </div>
      {operator && <p><a href="/operator">{t("shell.operatorConsole")}</a></p>}
      {children}
    </main>
  );
}
