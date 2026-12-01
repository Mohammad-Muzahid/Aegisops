"use client";
import useSWR, { type SWRConfiguration } from "swr";
import { api, tool } from "@/services/api";

export function useApi<T>(path: string | null, config?: SWRConfiguration<T>) {
  return useSWR<T>(path, (p: string) => api<T>(p), config);
}

/** Calls a read-only MCP tool through the API (cached by name + arguments). */
export function useTool<T>(name: string | null, args: Record<string, unknown> = {}, config?: SWRConfiguration<T>) {
  return useSWR<T>(name ? ["tool", name, JSON.stringify(args)] : null, () => tool<T>(name as string, args), {
    revalidateOnFocus: false,
    ...config,
  });
}
