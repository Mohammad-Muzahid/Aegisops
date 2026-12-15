import type { AutomationUnit } from "@/types/api";

const PER: Record<AutomationUnit, number> = { seconds: 1, minutes: 60, hours: 3600, days: 86400 };

/** Why a check interval is not allowed, or null. Same limits as the API (services/automation.py). */
export function scheduleError(every: string, unit: AutomationUnit): string | null {
  const n = Number(every);
  if (!Number.isInteger(n) || n < 1) return "Enter a whole number";
  const s = n * PER[unit];
  return s < 10 ? "The shortest time is 10 seconds" : s > 30 * 86400 ? "The longest time is 30 days" : null;
}
