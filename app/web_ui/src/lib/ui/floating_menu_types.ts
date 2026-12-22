export type FloatingMenuItem = {
  label: string
  // Optional second line, for menus where the label alone isn't enough.
  description?: string
  // note and active only show on an item with no href and no description.
  // Grey text after the label, such as a count.
  note?: string
  // The current choice, for a menu that picks one of its items.
  active?: boolean
  divider_before?: boolean
  href?: string
  target?: string
  rel?: string
  onclick?: () => void
  hidden?: boolean
  header?: boolean
}
