export type SampleEvaluationResultStatus =
  | "accepted"
  | "rejected"
  | "needs_modification";

export type SampleEvaluationNextAction =
  | "proceed_to_quote"
  | "revise_sample"
  | "close_request"
  | "further_review";

export type SampleEvaluationListItem = {
  id: string;
  sample_id: string;
  /** The item this evaluation judges, and its line number. */
  sample_item_id: string;
  sample_line_no: number | null;
  evaluation_date: string;
  result_status: SampleEvaluationResultStatus;
  comments: string | null;
  next_action: SampleEvaluationNextAction;
  evaluated_by_user_id: string;
  evaluated_by_name: string | null;
  created_at: string;
};

export type CreateSampleEvaluationRequest = {
  evaluation_date: string;
  result_status: SampleEvaluationResultStatus;
  comments?: string | null;
  next_action: SampleEvaluationNextAction;
};

/** One evaluation sitting: a result for each item evaluated, saved together. */
export type SampleEvaluationItemInput = {
  sample_item_id: string;
  result_status: SampleEvaluationResultStatus;
  next_action: SampleEvaluationNextAction;
  comments?: string | null;
};

export type CreateSampleEvaluationsRequest = {
  evaluation_date: string;
  items: SampleEvaluationItemInput[];
};
