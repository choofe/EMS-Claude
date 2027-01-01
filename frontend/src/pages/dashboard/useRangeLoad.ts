import type { KpiRange } from "../../api/resources";
import { useLoad } from "../../lib/useLoad";

/**
 * Figures of another range or group are never shown. A change of a section's own switch (period, list length) keeps the
 * page in place until the new answer arrives, instead of blanking the whole tab.
 */
export function useRangeLoad<T>(range: KpiRange, loader: () => Promise<T>, switches: readonly unknown[]) {
  const key = JSON.stringify(range);
  const { data, error } = useLoad(async () => ({ key, value: await loader() }), [key, ...switches]);
  return { data: data?.key === key ? data.value : null, error };
}
