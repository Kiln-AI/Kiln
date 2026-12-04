import { describe, expect, it, vi } from "vitest"

vi.mock("posthog-js", () => ({ default: { capture: vi.fn() } }))

import {
  DriveTracker,
  EbAnalytics,
  VisibilityClock,
  drop_reason_counts,
  input_size_bucket,
  refine_shown,
  type DriveSetup,
} from "./eb_analytics"
import type { PipelineFrame } from "./pipeline_frames"

type Sent = { event: string; props: Record<string, unknown> }

function analytics(): { eb: EbAnalytics; sent: Sent[] } {
  const sent: Sent[] = []
  const eb = new EbAnalytics(
    (event, props) => sent.push({ event, props }),
    () => "session-1",
  )
  return { eb, sent }
}

const SETUP: DriveSetup = {
  multi_turn: true,
  num_cases: 3,
  num_planned: 3,
  is_top_off: false,
  turns: 4,
  models: {
    agent_model_id: "agent-model",
    agent_provider: "openrouter",
    su_model_id: "su-model",
    su_provider: "anthropic",
    judge_model_id: "judge-model",
    judge_provider: "openai",
  },
}

function tracker(now: () => number = () => 1000) {
  const { eb, sent } = analytics()
  const drive = new DriveTracker(eb, SETUP, now, () => "drive-1")
  return { drive, sent }
}

const STARTED: PipelineFrame = {
  type: "batch_started",
  batch_tag: "tag",
  total_cases: 3,
  drive_concurrency: 10,
  review_concurrency: 8,
}

function judged(case_index: number): PipelineFrame {
  return {
    type: "case_judged",
    case_index,
    leaf_run_id: `leaf-${case_index}`,
    raw_input: "secret input",
    raw_output: "secret output",
    judge_score: "pass",
    judge_reasoning: "secret reasoning",
    total_cost: 0,
  }
}

describe("EbAnalytics", () => {
  it("never throws when sending fails", () => {
    const eb = new EbAnalytics(() => {
      throw new Error("network")
    })
    const error = vi.spyOn(console, "error").mockImplementation(() => {})
    expect(() =>
      eb.capture("eval_v2_builder_opened", { is_multi_turn: false }),
    ).not.toThrow()
    expect(error).toHaveBeenCalled()
    error.mockRestore()
  })

  it("stamps every event with the builder session id", () => {
    const { eb, sent } = analytics()
    eb.capture("eval_v2_builder_opened", { is_multi_turn: true })
    expect(sent).toEqual([
      {
        event: "eval_v2_builder_opened",
        props: { is_multi_turn: true, builder_session_id: "session-1" },
      },
    ])
  })
})

describe("input_size_bucket", () => {
  it.each([
    [null, null],
    [undefined, null],
    [0, "<32k"],
    [32 * 1024 - 1, "<32k"],
    [32 * 1024, "32-128k"],
    [128 * 1024, "128-512k"],
    [512 * 1024, ">512k"],
    [2_000_000, ">512k"],
  ])("%s → %s", (chars, bucket) => {
    expect(input_size_bucket(chars)).toBe(bucket)
  })
})

describe("drop_reason_counts", () => {
  it("counts reasons, with unknown for a drop without one", () => {
    expect(
      drop_reason_counts([
        { drop_reason: "no_fit" },
        { drop_reason: "limit" },
        { drop_reason: "no_fit" },
        {},
        { drop_reason: null },
      ]),
    ).toEqual({ no_fit: 2, limit: 1, unknown: 2 })
  })
})

describe("refine_shown", () => {
  it.each([
    [10, 0, 10, "none"],
    [8, 2, 10, "continue_first"],
    [7, 3, 10, "refine_first"],
    [5, 5, 10, "refine_only"],
    // Nothing fit, though fewer than half dropped (generation lost the rest).
    [0, 3, 10, "refine_only"],
  ])(
    "%s grounded, %s of %s dropped → %s",
    (grounded, dropped, planned, expected) => {
      expect(refine_shown(grounded, dropped, planned)).toBe(expected)
    },
  )
})

describe("VisibilityClock", () => {
  it("leaves hidden time out of the wait", () => {
    let now = 0
    let hidden = false
    const clock = new VisibilityClock(
      () => now,
      () => hidden,
    )
    const mark = clock.mark()
    now = 1000
    hidden = true
    clock.on_visibility_change()
    now = 6000
    hidden = false
    clock.on_visibility_change()
    now = 7000
    expect(clock.since(mark)).toEqual({ wait_ms: 2000, hidden_ms: 5000 })
  })

  it("counts a hide that is still going on", () => {
    let now = 0
    let hidden = false
    const clock = new VisibilityClock(
      () => now,
      () => hidden,
    )
    const mark = clock.mark()
    now = 500
    hidden = true
    clock.on_visibility_change()
    now = 2500
    expect(clock.since(mark)).toEqual({ wait_ms: 500, hidden_ms: 2000 })
  })

  it("listens for visibility changes until detached", () => {
    const target = new EventTarget()
    const clock = new VisibilityClock()
    const spy = vi.spyOn(clock, "on_visibility_change")
    const detach = clock.attach(target as Document)
    target.dispatchEvent(new Event("visibilitychange"))
    detach()
    target.dispatchEvent(new Event("visibilitychange"))
    // Once on attach, once for the event before detaching.
    expect(spy).toHaveBeenCalledTimes(2)
  })
})

describe("DriveTracker", () => {
  it("sends started on batch_started, with the server's concurrency", () => {
    const { drive, sent } = tracker()
    drive.on_frame(STARTED)
    expect(sent).toEqual([
      {
        event: "eval_v2_drive_started",
        props: {
          drive_id: "drive-1",
          multi_turn: true,
          num_cases: 3,
          is_top_off: false,
          turns: 4,
          drive_concurrency: 10,
          review_concurrency: 8,
          ...SETUP.models,
          builder_session_id: "session-1",
        },
      },
    ])
  })

  it("sends a case failure with role, status and size bucket, never the message", () => {
    const { drive, sent } = tracker()
    drive.on_frame({
      type: "case_failed",
      case_index: 1,
      stage: "judge",
      code: "judge_failed",
      message: "StructuredOutputParseError: secret model output",
      error_type: "StructuredOutputParseError",
      role: "judge",
      http_status: null,
      finish_reason: "length",
      input_chars: 600_000,
    })
    expect(sent).toEqual([
      {
        event: "eval_v2_pipeline_case_failed",
        props: {
          drive_id: "drive-1",
          stage: "judge",
          code: "judge_failed",
          error_type: "StructuredOutputParseError",
          role: "judge",
          http_status: null,
          finish_reason: "length",
          input_size_bucket: ">512k",
          builder_session_id: "session-1",
        },
      },
    ])
    expect(JSON.stringify(sent)).not.toContain("secret")
  })

  it("reads a failure without a role or size from an older stream as other", () => {
    const { drive, sent } = tracker()
    drive.on_frame({
      type: "case_failed",
      case_index: 0,
      stage: "drive",
      code: "missing_trace",
      message: "no trace",
    })
    expect(sent[0].props).toMatchObject({
      role: "other",
      error_type: null,
      http_status: null,
      finish_reason: null,
      input_size_bucket: null,
    })
  })

  it("finishes a completed drive with counts, timing and duration", () => {
    let now = 1000
    const { drive, sent } = tracker(() => now)
    drive.on_frame(STARTED)
    drive.on_frame(judged(0))
    drive.on_frame(judged(2))
    drive.on_frame({
      type: "case_failed",
      case_index: 1,
      stage: "drive",
      code: "unexpected_error",
      message: "BadRequestError: secret",
      error_type: "BadRequestError",
      role: "agent",
      http_status: 400,
    })
    const timing = {
      judge: { calls: 2, total_ms: 400, p50_ms: 200, p95_ms: 200 },
    }
    drive.on_frame({
      type: "batch_completed",
      judged: 2,
      failed: 1,
      batch_tag: "tag",
      total_cost: 0.1,
      timing,
      total_turns: 8,
    })
    now = 61_000
    drive.finish({ errored: false, cancelled: false })
    drive.finish({ errored: true, cancelled: false })

    const finished = sent.filter((s) => s.event === "eval_v2_drive_finished")
    expect(finished).toEqual([
      {
        event: "eval_v2_drive_finished",
        props: {
          drive_id: "drive-1",
          multi_turn: true,
          outcome: "completed",
          started: true,
          cancelled: false,
          num_planned: 3,
          num_succeeded: 2,
          num_case_failed: 1,
          num_failed_by_stage: { drive: 1 },
          num_failed_by_role: { agent: 1 },
          duration_ms: 60_000,
          total_turns: 8,
          timing,
          builder_session_id: "session-1",
        },
      },
    ])
  })

  it.each([
    [[], { errored: true, cancelled: false }, "failed", false],
    [[STARTED], { errored: false, cancelled: true }, "aborted", true],
    // A cancel after batch_completed leaves the batch completed.
    [
      [
        STARTED,
        {
          type: "batch_completed",
          judged: 1,
          failed: 0,
          batch_tag: "tag",
          total_cost: 0,
        },
      ],
      { errored: false, cancelled: true },
      "completed",
      true,
    ],
    [
      [STARTED, { type: "batch_aborted", error: "x", stage: "judge" }],
      { errored: false, cancelled: false },
      "aborted",
      true,
    ],
    [
      [STARTED, { type: "batch_failed", code: "internal_error", message: "x" }],
      { errored: true, cancelled: false },
      "failed",
      true,
    ],
    // The stream ended with no batch_completed.
    [[STARTED], { errored: false, cancelled: false }, "failed", true],
  ] as [
    PipelineFrame[],
    { errored: boolean; cancelled: boolean },
    string,
    boolean,
  ][])("outcome %#", (frames, end, outcome, started) => {
    const { drive, sent } = tracker()
    frames.forEach((frame) => drive.on_frame(frame))
    drive.finish(end)
    const finished = sent.find((s) => s.event === "eval_v2_drive_finished")
    expect(finished?.props).toMatchObject({ outcome, started })
  })

  it("keeps an aborted batch's timing and turns", () => {
    const { drive, sent } = tracker()
    const timing = { agent: { calls: 1, total_ms: 9, p50_ms: 9, p95_ms: 9 } }
    drive.on_frame(STARTED)
    drive.on_frame({
      type: "batch_aborted",
      error: "x",
      stage: "judge",
      timing,
      total_turns: 3,
    })
    drive.finish({ errored: false, cancelled: false })
    const finished = sent.find((s) => s.event === "eval_v2_drive_finished")
    expect(finished?.props).toMatchObject({
      outcome: "aborted",
      timing,
      total_turns: 3,
    })
  })

  it("sends batch_failed and batch_aborted with the drive id", () => {
    const { drive, sent } = tracker()
    drive.on_frame({
      type: "batch_failed",
      code: "internal_error",
      message: "x",
    })
    drive.on_frame({
      type: "batch_aborted",
      error: "secret",
      stage: "judge",
      error_type: "AuthenticationError",
      http_status: 401,
    })
    expect(sent.map((s) => [s.event, s.props])).toEqual([
      [
        "eval_v2_pipeline_batch_failed",
        {
          drive_id: "drive-1",
          code: "internal_error",
          builder_session_id: "session-1",
        },
      ],
      [
        "eval_v2_pipeline_batch_aborted",
        {
          drive_id: "drive-1",
          stage: "judge",
          error_type: "AuthenticationError",
          http_status: 401,
          builder_session_id: "session-1",
        },
      ],
    ])
  })
})
