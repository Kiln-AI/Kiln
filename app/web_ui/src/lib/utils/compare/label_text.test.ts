import { describe, expect, it } from "vitest"
import { fit_label } from "./label_text"

const CHARACTER_WIDTH = 7
const text_width = (text: string) => text.length * CHARACTER_WIDTH

describe("fit_label", () => {
  const fit = (name: string, suffix: string, characters: number, n: number) =>
    fit_label(name, suffix, characters * CHARACTER_WIDTH, n, text_width)

  it.each([
    {
      name: "wraps between words",
      args: ["Follows refund policy", "", 14, 3],
      expected: ["Follows refund", "policy"],
    },
    {
      name: "cuts a name that's too long",
      args: ["Explains every step of the process", "", 14, 2],
      expected: ["Explains every", "step of the p…"],
    },
    {
      name: "keeps the score's name when it cuts",
      args: ["Tone and style guide", ": Warmth", 16, 1],
      expected: ["Tone an…: Warmth"],
    },
    {
      name: "cuts both when the score's name is too long by itself",
      args: ["Tone", ": A long score name", 10, 1],
      expected: ["Tone: A l…"],
    },
    {
      name: "breaks a word that's longer than a line",
      args: ["responseformat", "", 8, 3],
      expected: ["response", "format"],
    },
    {
      name: "breaks a long word after its punctuation",
      args: ["refund_policy-check/v2", "", 9, 3],
      expected: ["refund_", "policy-", "check/v2"],
    },
  ] as {
    name: string
    args: [string, string, number, number]
    expected: string[]
  }[])("$name", ({ args, expected }) => {
    expect(fit(...args)).toEqual(expected)
  })
})
