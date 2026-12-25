// @vitest-environment jsdom
import { afterEach, describe, expect, it } from "vitest"
import { cleanup, render, screen } from "@testing-library/svelte"
import RunEvalButton from "./run_eval_button.svelte"

const button = (props: Record<string, unknown>) => {
  render(RunEvalButton, { props: { label: "Run Eval", ...props } })
  return screen.getByRole("button")
}

describe("RunEvalButton", () => {
  afterEach(cleanup)

  it.each([
    [{}, "btn-primary"],
    [{ btn_primary: false }, "btn-outline"],
  ])("with %o is %s", (props, color) => {
    expect(button(props).classList).toContain(color)
  })

  it("is grey with btn_grey", () => {
    const { classList } = button({ btn_primary: false, btn_grey: true })
    expect(classList).not.toContain("btn-outline")
    expect(classList).not.toContain("btn-primary")
  })

  it.each([
    ["not_started", "Run Eval"],
    ["running", "Running..."],
    ["complete", "Eval Complete"],
    ["complete_with_errors", "Eval Errors"],
  ])("when %s says %s", (eval_state, label) => {
    expect(button({ eval_state }).textContent?.trim()).toBe(label)
  })
})
