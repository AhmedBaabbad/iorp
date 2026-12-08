import { apiClient } from "@/lib/api-client";
import type { Page } from "@/lib/pagination";
import type { TransportValues } from "@/features/reference-directory/DirectorySelect";
import type { ShipmentStatus } from "./types";

export const TRIP_STATUSES = ["planning", "departed", "completed", "cancelled"] as const;
export type TripStatus = (typeof TRIP_STATUSES)[number];
export type TripMode = "factory_delivery" | "carrier" | "customer_pickup";
export type TripSummary = TripTransport & {mode?: TripMode; id: string; number: string; status: TripStatus; shared: boolean; customer_count: number;
  stop: number; stop_count: number; note_count: number};
export type Batch = {order_id: string; order_no: string; batch: number | null; total: number};
export type TripTransport = TransportValues & {driver_name?: string | null; driver_phone?: string | null; driver_id_no?: string | null;
  vehicle_plate?: string | null; vehicle_type?: string | null; carrier_name?: string | null; tracking_no?: string | null};
export type TripRow = TripTransport & {id: string; trip_no: string; mode: TripMode; status: TripStatus; trip_date: string;
  customer_count: number; note_count: number; shared: boolean; has_exceptions?: boolean; notes: string | null;
  departed_at?: string | null; completed_at?: string | null};
export type TripNote = {id: string; number: string; status: ShipmentStatus; current_attempt: boolean; address: string | null; city: string | null;
  recipient: string | null; phone: string | null; quantities: Record<string, string>; net_weight: string | null; batches: Batch[]};
export type Trip = TripRow & {stops: {id: string; sequence: number; customer_name: string; notes: TripNote[]}[];
  quantities: Record<string, string>; net_weight: string | null; packaging_weight?: string; other_weight?: string; gross_weight?: string; gate_weight_kg: string | null;
  weight_check: {difference_kg: string; within_tolerance: boolean} | null;
  history: {action: string; reason: string | null; at: string}[]};
export type TripDraft = TripTransport & {mode: TripMode; trip_date: string; shipment_id?: string; notes?: string | null};
export type SplitBatch = {date: string; lines: {order_item_id: string; quantity: string}[]};

const PATH = "/shipping/trips";
export const listTrips = (query: string) => apiClient<Page<TripRow>>(`${PATH}?${query}`);
export const getTrip = (id: string) => apiClient<Trip>(`${PATH}/${id}`);
export const createTrip = (body: TripDraft) => apiClient<Trip>(PATH, {method: "POST", body});
export const updateTrip = (id: string, body: TripDraft) => apiClient<Trip>(`${PATH}/${id}`, {method: "PATCH", body});
export const availableTripNotes = (search: string) =>
  apiClient<{id: string; number: string; customer_name: string}[]>(`${PATH}/available-notes?${new URLSearchParams({search})}`);
export const changeTrip = (id: string, path: string, method: "POST" | "DELETE" | "PUT", body?: object) =>
  apiClient<Trip>(`${PATH}/${id}/${path}`, {method, body});
export const splitOrderBatches = (id: string, batches: SplitBatch[]) =>
  apiClient<{id: string; number: string}[]>(`/shipping/orders/${id}/split-batches`, {method: "POST", body: {batches}});
