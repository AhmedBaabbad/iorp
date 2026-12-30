import { Suspense } from "react";

import { PermissionGate } from "@/features/auth/permission-gate";
import { AiUsageList } from "@/features/ai/AiUsageList";
import { AI } from "@/lib/ai-permissions";

export default function Page() {
  return <PermissionGate code={AI.USAGE_VIEW}><Suspense><AiUsageList /></Suspense></PermissionGate>;
}
