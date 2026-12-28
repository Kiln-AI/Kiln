// Lists what doesn't fit on its line, on the page as it is now:
//   LABEL    a button, link, or other label on more than one line
//   DROPPED  a button or a name that fell below the text it stands beside
//   ITEMS    cards in a row, or items of a list: the lines of text in each, and the texts that wrap
// Run it on an open page: playwright-cli --raw eval "$(cat .agents/skills/kiln-ui/wraps.js)"
() => {
  const LABEL =
    "button, a, th, label, summary, [role=button], [role=tab], [role=menuitem]"
  const quote = (el) =>
    `"${el.textContent.trim().replace(/\s+/g, " ").slice(0, 60)}"`
  const own_text = (el) =>
    [...el.childNodes].filter((n) => n.nodeType === 3 && n.data.trim())
  const texts = (root) =>
    [root, ...root.querySelectorAll("*")].filter(
      (el) =>
        own_text(el).length &&
        !el.closest("svg, script, style, td") &&
        el.checkVisibility({ visibilityProperty: true, opacityProperty: true }),
    )
  const boxes = (node, from = 0, to = node.length) => {
    const range = document.createRange()
    range.setStart(node, from)
    range.setEnd(node, to)
    return [...range.getClientRects()].filter((box) => box.width > 1)
  }
  // Boxes that overlap by more than half their height are on the same line.
  const lines = (all) => {
    const found = []
    for (const box of [...all].sort((a, b) => a.top - b.top)) {
      const last = found[found.length - 1]
      if (last && last.bottom - box.top > box.height / 2)
        last.bottom = Math.max(last.bottom, box.bottom)
      else found.push({ bottom: box.bottom })
    }
    return found.length
  }
  const text_lines = (el) => lines(own_text(el).flatMap((n) => boxes(n)))
  const ends_with_one_word = (el) => {
    const node = own_text(el).pop()
    const words = [...node.data.matchAll(/\S+/g)].slice(-2)
    if (words.length < 2) return false
    const [before, last] = words.map((w) =>
      boxes(node, w.index, w.index + w[0].length).pop(),
    )
    return !!before && !!last && last.top >= before.bottom - 2
  }

  const out = []
  for (const el of texts(document.body)) {
    const label = el.closest(LABEL)
    if (!label || getComputedStyle(label).display === "inline") continue
    if (texts(label).length === 1 && text_lines(el) > 1)
      out.push(`LABEL on ${text_lines(el)} lines: ${quote(el)}`)
  }
  // A button or a name that dropped below the text it stands beside. A row of four or more is meant to wrap.
  const is_inline = (node) =>
    node.nodeType === 1 && getComputedStyle(node).display === "inline"
  const rects = (node) =>
    node.nodeType === 3 ? boxes(node) : [...node.getClientRects()]
  for (const parent of document.body.querySelectorAll("*")) {
    const { display, flexWrap, flexDirection } = getComputedStyle(parent)
    const is_row =
      display.includes("flex") &&
      flexDirection === "row" &&
      flexWrap !== "nowrap"
    const parts = [...parent.childNodes].filter((n) =>
      n.nodeType === 1 ? texts(n).length === 1 : own_text(parent).includes(n),
    )
    if (parts.length > 3) continue
    for (const [i, part] of parts.slice(1).entries()) {
      const before = parts[i]
      if (!is_row && !(is_inline(before) && is_inline(part))) continue
      const [above, below] = [rects(before), rects(part)]
      if (
        lines(above) === 1 &&
        lines(below) === 1 &&
        below[0].top >= above[0].bottom - 2
      )
        out.push(
          `DROPPED to a line of its own: ${quote(part)}, after ${quote(before)}`,
        )
    }
  }
  // Cards in a row, and the items of a list, from the inside out.
  const seen = new Set()
  for (const parent of [...document.body.querySelectorAll("*")].reverse()) {
    const items = [...parent.children].filter((el) => texts(el).length)
    if (
      items.length < 2 ||
      items.some(
        (el) =>
          el.tagName !== items[0].tagName ||
          el.className !== items[0].className,
      )
    )
      continue
    const counts = items.map((el) =>
      lines(texts(el).flatMap((t) => own_text(t).flatMap((n) => boxes(n)))),
    )
    const [top, next_top] = items.map((el) => el.getBoundingClientRect().top)
    const uneven = Math.abs(top - next_top) < 2 && new Set(counts).size > 1
    const wrapped = items
      .flatMap(texts)
      .filter((el) => text_lines(el) > 1 && !seen.has(el))
    if (!uneven && !wrapped.length) continue
    out.push(`ITEMS with ${counts.join(", ")} lines, from ${quote(items[0])}`)
    for (const el of wrapped) {
      seen.add(el)
      const orphan = ends_with_one_word(el) ? ", one word on the last" : ""
      out.push(`  ${text_lines(el)} lines${orphan}: ${quote(el)}`)
    }
  }
  return out
}
