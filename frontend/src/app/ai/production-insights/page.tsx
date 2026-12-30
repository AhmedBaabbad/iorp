import { PermissionGate } from "@/features/auth/permission-gate";
import { ProductionInsightsPage } from "@/features/ai/ProductionInsightsPage";
import { AI } from "@/lib/ai-permissions";

/** Shown to holders of ai:production_insights:generate; the server also needs one production read, and decides. */
export default function Page() {
  return <PermissionGate code={AI.GENERATE}><ProductionInsightsPage /></PermissionGate>;
}
