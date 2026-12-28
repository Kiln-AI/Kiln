// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from "vitest"
import { cleanup, render, screen } from "@testing-library/svelte"
import Intro from "./intro.svelte"

afterEach(cleanup)

describe("Intro", () => {
  it.each([
    { style: {}, classes: ["btn", "btn-primary"] },
    {
      style: { is_outlined: true },
      classes: ["btn", "btn-outline", "btn-primary"],
    },
    { style: { is_primary: false }, classes: ["btn"] },
  ])("styles links and buttons with $style alike", ({ style, classes }) => {
    const button = { label: "Go", is_primary: true, ...style }
    render(Intro, {
      props: {
        title: "Title",
        action_buttons: [
          { ...button, href: "/somewhere" },
          { ...button, onClick: vi.fn() },
        ],
      },
    })
    for (const role of ["link", "button"]) {
      const { classList } = screen.getByRole(role, { name: "Go" })
      expect([...classList].sort()).toEqual(classes)
    }
  })
})
