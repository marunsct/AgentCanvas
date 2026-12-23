/** A project's tables (HELP-1b), shared by the Tables page and the Add row step's table picker. */
import { useQuery } from "@tanstack/react-query";
import { apiFetch } from "../api/client";
import type { TableOut } from "../api/generated";
import { PROJECT_ID } from "../api/queries";

export const TABLES = ["tables", PROJECT_ID] as const;

export function useTables() {
  return useQuery({ queryKey: TABLES, queryFn: () => apiFetch<TableOut[]>(`/projects/${PROJECT_ID}/tables`) });
}
