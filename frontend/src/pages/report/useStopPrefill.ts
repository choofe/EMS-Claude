import { useEffect, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { equipmentApi } from "../../api/resources";
import type { EquipmentOption } from "./reportForm";

/** Address of the form opened from a running stop: a failure report for that equipment. */
export const stopReportPath = (equipmentId: number) => `/reports/new?stopped_equipment=${equipmentId}`;

/**
 * The form was opened from a running stop. A blank form is filled at once. A form that already holds something (the
 * restored draft) is NEVER overwritten silently: `waiting` is then true and the author decides.
 * While the request stays in the address, `asked` locks that equipment in the form (so it also survives a page reload);
 * leaving through the menu, filing the report or keeping another draft drops it.
 */
export function useStopPrefill(o: {
  ready: boolean; blank: boolean; sameAsAsked: (equipmentId: number) => boolean;
  fill: (equipment: EquipmentOption) => void; unavailable: () => void;
}) {
  const [params, setParams] = useSearchParams();
  const asked = Number(params.get("stopped_equipment")) || null;
  const [waiting, setWaiting] = useState(false);
  const done = () => { setWaiting(false); setParams({}, { replace: true }); };
  const latest = useRef(o);
  latest.current = o; // the lookup below may finish long after the form has changed
  useEffect(() => {
    if (asked === null) { setWaiting(false); return; } // left the request (e.g. the menu link): nothing to decide any more
    if (!o.ready) return;
    const keepWhatIsThere = () => setWaiting(!latest.current.sameAsAsked(asked));
    if (!o.blank) { keepWhatIsThere(); return; }
    let alive = true;
    equipmentApi.get(asked).then((e) => {
      if (!alive) return;
      if (!latest.current.blank) { keepWhatIsThere(); return; } // typed meanwhile: never overwritten
      if (e.is_active) { latest.current.fill(e); return; }
      latest.current.unavailable();
      done();
    }).catch(() => { if (!alive) return; latest.current.unavailable(); done(); });
    return () => { alive = false; };
    // decided once per request and when the two-versions question is answered; later edits must not re-trigger it
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [asked, o.ready]);
  return { waiting, asked, keep: done };
}
