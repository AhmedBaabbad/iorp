import { PermissionGate } from "@/features/auth/permission-gate";
import { AiSettingsPage } from "@/features/ai/AiSettingsPage";
import { AI } from "@/lib/ai-permissions";

export default function Page() {
  return <PermissionGate code={AI.SETTINGS_MANAGE}><AiSettingsPage /></PermissionGate>;
}
