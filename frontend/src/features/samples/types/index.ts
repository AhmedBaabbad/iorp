export type SampleStatus =
  | "requested"
  | "in_preparation"
  | "delivered"
  | "evaluated"
  | "cancelled";

/** Where one sample item stands; never chosen by hand (backend commercial/domain/sample_outcome.py). */
export type SampleItemOutcome = "pending" | "accepted" | "rejected" | "needs_modification" | "revised" | "cancelled";

/** The sample's final outcome, worked out from its items. */
export type SampleFinalOutcome = "pending" | "accepted" | "partially_accepted" | "rejected" | "cancelled";

export type RequestedSpec = Record<string, unknown>;
export type SampleProductDefinition = {
  key: string; name_ar: string; name_en: string; active: boolean; default_unit: string | null;
  properties: import('@/lib/spec-rows').SpecTemplateProperty[];
};

/** One requested item of a sample: a product, its specification (5 mm, 12 mm…) and quantity. */
export type SampleItem = {
  id: string;
  line_no: number;
  product_type: string;
  requested_spec_json: RequestedSpec | null;
  property_values: RequestedSpec | null;
  quantity: string | null;
  unit: string | null;
  /** The earlier item of the same sample this item modifies. */
  revises_item_id: string | null;
  cancelled_at: string | null;
  outcome: SampleItemOutcome;
  /** Date of the latest evaluation the outcome follows. */
  evaluated_at: string | null;
  product_definition: SampleProductDefinition | null;
};

export type SampleListItem = {
  id: string;
  customer_id: string;
  /** On a list page: the customer, read once for the page. */
  customer_name?: string | null;
  customer_name_ar?: string | null;
  customer_name_en?: string | null;
  customer_code?: string | null;
  sample_code: string;
  is_sample_requested: boolean;
  request_date: string;
  status: SampleStatus;
  final_outcome: SampleFinalOutcome;
  items: SampleItem[];
  created_by_user_id: string;
  created_by_name: string | null;
  created_at: string;
  updated_at: string;
};

export type SampleData = SampleListItem & {
  notes: string | null;
};

/** An item as a form sends it: with id it is kept, without id it is added; an item left out is removed. */
export type SampleItemInput = {
  id?: string;
  product_type: string;
  property_values: RequestedSpec | null;
  quantity: number | null;
  unit: string | null;
  revises_item_id?: string | null;
  cancelled?: boolean;
};

export type CreateSampleRequest = {
  customer_id: string;
  status?: SampleStatus;
  is_sample_requested: boolean;
  request_date: string;
  notes?: string | null;
  items: SampleItemInput[];
};

export type UpdateSampleRequest = {
  is_sample_requested?: boolean;
  request_date?: string;
  status?: SampleStatus;
  notes?: string | null;
  items?: SampleItemInput[];
};

export type SampleDeletionImpact = {
  evaluations: number;
  quotes: number;
  is_blocked: boolean;
};
