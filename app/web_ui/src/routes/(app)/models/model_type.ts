// Mirrors MODEL_TYPE_DECISION in libs/core/kiln_ai/adapters/ml_model_list.py.
// Only "decision" gets special treatment in the models view; any other value, or none, gets none.
export const MODEL_TYPE_DECISION = "decision"

export function is_decision_model(model: {
  model_type?: string | null
}): boolean {
  return model.model_type === MODEL_TYPE_DECISION
}
