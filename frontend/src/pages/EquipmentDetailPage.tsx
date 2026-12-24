import { Alert, Button, Typography } from "@mui/material";
import AddIcon from "@mui/icons-material/Add";
import { Link as RouterLink, Navigate, useParams } from "react-router-dom";
import { ApiError } from "../api/http";
import { equipmentApi } from "../api/resources";
import { useAuth } from "../auth/AuthProvider";
import { ErrorAlert, Ltr, PageHeader } from "../components/common";
import { canReport } from "../lib/access";
import { useLoad } from "../lib/useLoad";
import { EquipmentFailureCard } from "./episodes/EquipmentFailureCard";
import { ReportsListPage } from "./reports/ReportsListPage";

/** One equipment: its state and counts, the running stop, earlier stops, then its reports. */
export function EquipmentDetailPage() {
  const id = Number(useParams().id);
  if (!Number.isInteger(id) || id <= 0) return <Navigate to="/equipment" replace />;
  return <Content key={id} id={id} />;   // keyed: nothing of the previous equipment survives a change of address
}

function Content({ id }: { id: number }) {
  const { user } = useAuth();
  const { data: equipment, error } = useLoad(() => equipmentApi.get(id), [id]);
  // Not readable is normal for an inactive or moved equipment: its earlier reports stay visible below.
  const unavailable = error instanceof ApiError && error.status === 404;
  return (
    <>
      <PageHeader title={equipment ? `تجهیز ${equipment.equipment_code}` : "تجهیز"} actions={(
        <>
          <Button component={RouterLink} to="/equipment">فهرست تجهیزات</Button>
          {canReport(user) && <Button variant="contained" startIcon={<AddIcon />} component={RouterLink} to="/reports/new">ثبت گزارش</Button>}
        </>
      )} />
      {equipment && (
        <Typography variant="body2" color="text.secondary" sx={{ mb: 1.5 }}>
          {equipment.group_name} (<Ltr>{equipment.group_code}</Ltr>){equipment.description ? ` · ${equipment.description}` : ""}
        </Typography>
      )}
      {unavailable ? <Alert severity="info" sx={{ mb: 1.5 }}>مشخصات این تجهیز برای شما قابل نمایش نیست.</Alert> : <ErrorAlert error={error} />}
      <EquipmentFailureCard equipmentId={id} active={equipment?.is_active} canFile={canReport(user)} />
      <ReportsListPage equipmentId={id} />
    </>
  );
}
