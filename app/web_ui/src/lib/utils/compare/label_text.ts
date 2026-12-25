import * as echarts from "echarts"

/** The width of a label's text. */
export type TextWidth = (text: string) => number

/** Adds up the widths of the characters, to measure each of them only once. */
export function text_width_in(font: string): TextWidth {
  const widths = new Map<string, number>()
  return (text) => {
    let total = 0
    for (const character of text) {
      let width = widths.get(character)
      if (width === undefined) {
        width = echarts.format.getTextRect(character, font).width
        widths.set(character, width)
      }
      total += width
    }
    return total
  }
}

/** Breaks a word after a "_", "-" or "/" where it can. */
function break_word(
  word: string,
  max_width: number,
  text_width: TextWidth,
): string[] {
  const pieces = [""]
  for (const character of word) {
    const piece = pieces[pieces.length - 1]
    if (piece === "" || text_width(piece + character) <= max_width) {
      pieces[pieces.length - 1] = piece + character
      continue
    }
    const [start] = piece.match(/^.*[-_/]/) ?? [piece]
    const rest = piece.slice(start.length) + character
    if (text_width(rest) <= max_width) {
      pieces.splice(-1, 1, start, rest)
    } else {
      pieces.push(character)
    }
  }
  return pieces
}

function wrap(
  text: string,
  max_width: number,
  text_width: TextWidth,
): string[] {
  const lines: string[] = []
  for (const word of text.trim().split(/\s+/)) {
    const line = lines[lines.length - 1]
    if (line !== undefined && text_width(`${line} ${word}`) <= max_width) {
      lines[lines.length - 1] = `${line} ${word}`
    } else {
      lines.push(...break_word(word, max_width, text_width))
    }
  }
  return lines
}

/**
 * Wraps a name, cutting it short when it's too long. `suffix` is kept whole
 * unless it's too long by itself.
 */
export function fit_label(
  name: string,
  suffix: string,
  max_width: number,
  max_lines: number,
  text_width: TextWidth,
): string[] {
  const whole = wrap(name + suffix, max_width, text_width)
  if (whole.length <= max_lines) return whole

  const characters = [...name]
  const cut_to = (length: number) =>
    wrap(
      `${characters.slice(0, length).join("").trimEnd()}…${suffix}`,
      max_width,
      text_width,
    )
  if (suffix !== "" && cut_to(1).length > max_lines) {
    return fit_label(name + suffix, "", max_width, max_lines, text_width)
  }

  let length = characters.length - 1
  while (length > 0 && cut_to(length).length > max_lines) length -= 1
  return cut_to(length)
}
