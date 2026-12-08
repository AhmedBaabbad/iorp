"use client";

import { useTranslations } from "next-intl";
import { StatusBadge, type Tone } from "@/components/ui/RecordLayout";
import type { ReturnStatus, ShipmentStatus } from "../types";
import type { TripStatus } from "../trips";

/** UI-UNIFIED: one colour per meaning, the same on a delivery note, a trip and a return:
 *  ready = info (blue), left the factory = progress (orange), delivered = success (green), exceptions = warning/danger. */
export const SHIPMENT_TONE: Record<ShipmentStatus, Tone> = {
  draft: "neutral", ready: "info", dispatched: "progress", delivered: "success", partially_delivered: "warning", returned: "danger",
  not_delivered: "danger", cancelled: "muted",
};
export const TRIP_TONE: Record<TripStatus, Tone> = { planning: "info", departed: "progress", completed: "success", cancelled: "muted" };
const RETURN_TONE: Record<ReturnStatus, Tone> = { requested: "progress", approved: "info", received: "success", rejected: "muted", cancelled: "muted" };

export function ShipmentStatusBadge({ status }: { status: ShipmentStatus }) {
  const t = useTranslations("shipping.statuses");
  return <StatusBadge tone={SHIPMENT_TONE[status]}>{t(status)}</StatusBadge>;
}

export function TripStatusBadge({ status }: { status: TripStatus }) {
  const t = useTranslations("shipping.trips.statuses");
  return <StatusBadge tone={TRIP_TONE[status]}>{t(status)}</StatusBadge>;
}

export function ReturnStatusBadge({ status }: { status: ReturnStatus }) {
  const t = useTranslations("shipping.returns.statuses");
  return <StatusBadge tone={RETURN_TONE[status]}>{t(status)}</StatusBadge>;
}
