const WIDE_DIALOG_MIN_BADGES = 12

export function badge_dialog_width(badge_count: number): "normal" | "wide" {
  return badge_count >= WIDE_DIALOG_MIN_BADGES ? "wide" : "normal"
}
