/** @type {import('tailwindcss').Config} */
import daisyui from "daisyui"
import typography from "@tailwindcss/typography"

export default {
  content: ["./src/**/*.{html,js,svelte,ts}"],
  safelist: ["h-18", "h-36", "h-60", "h-96"],
  theme: {
    extend: {
      fontFamily: {
        sans: ["InterVariable", "Inter", "system-ui", "sans-serif"],
      },
      colors: {
        // A score that got better, got worse, or didn't change. `band` is the
        // likely range of the score, `dark` its dot and arrow.
        "compare-better": {
          tint: "#DDF1EB",
          band: "#33B79D",
          dark: "#0B6B58",
        },
        "compare-worse": {
          tint: "#FBE1DB",
          band: "#E74D31",
          dark: "#A93018",
        },
        "compare-none": {
          band: "#9CA3AF",
          dark: "#4B5563",
        },
        // A score that's incomplete or leaves out cases. Readable on white and
        // on both tints, unlike `warning`.
        "compare-caution": "#855C10",
      },
    },
  },
  plugins: [typography, daisyui],
  daisyui: {
    themes: [
      {
        kilntheme: {
          primary: "#415CF5",
          "primary-content": "#ffffff",
          secondary: "#131517",
          "secondary-content": "#ffffff",
          accent: "#E74D31",
          "accent-content": "#ffffff",
          neutral: "#e7e5e4",
          "neutral-content": "#131517",
          "base-100": "#ffffff",
          "base-200": "#F5F5F5",
          "base-300": "#bebebe",
          "base-content": "#161616",
          info: "#D7AAF9",
          "info-content": "#0a1616",
          success: "#33B79D",
          "success-content": "#ffffff",
          warning: "#F4B544",
          "warning-content": "#0a1616",
          error: "#E74D31",
          "error-content": "#ffffff",
        },
      },
    ],
  },
}
