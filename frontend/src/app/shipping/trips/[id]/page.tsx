import { TripDetail } from "@/features/shipments/components/TripPages";

export default async function Page({params}: {params: Promise<{id: string}>}) {
  return <TripDetail id={(await params).id} />;
}
