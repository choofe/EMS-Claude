import { useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { equipmentApi } from "../../api/resources";
import type { EquipmentOption } from "./reportForm";

/** Address of the form opened from a running stop: a failure report for that equipment. */
export const stopReportPath = (equipmentId: number) => `/reports/new?stopped_equipment=${equipmentId}`;

/**
 * The form was opened from a running stop. A blank form is filled at once. A form that already holds something (the
 * restored draft) is NEVER overwritten silently: `waiting` is then true and the author decides.
 */
export function useStopPrefill(o: {
  ready: boolean; blank: boolean; sameAsAsked: (equipmentId: number) => boolean;
  fill: (equipment: EquipmentOption) => void; unavailable: () => void;
}) {
  const [params, setParams] = useSearchParams();
  const asked = Number(params.get("stopped_equipment")) || null;
  const [waiting, setWaiting] = useState(false);
  const done = () => { setWaiting(false); setParams({}, { replace: true }); };
  useEffect(() => {
    if (!o.ready || asked === null) return;
    if (!o.blank) { if (o.sameAsAsked(asked)) done(); else setWaiting(true); return; }
    let alive = true;
    equipmentApi.get(asked).then((e) => { if (!alive) return; if (e.is_active) o.fill(e); else o.unavailable(); done(); })
      .catch(() => { if (!alive) return; o.unavailable(); done(); });
    return () => { alive = false; };
    // decided once per request and when the two-versions question is answered; later edits must not re-trigger it
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [asked, o.ready]);
  return { waiting, keep: done };
}
