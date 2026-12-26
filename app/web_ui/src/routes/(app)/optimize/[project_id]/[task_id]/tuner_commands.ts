const SAFE_IN_A_SHELL = /^[\w.-]+$/

/**
 * The lines that install Harness Tuner and start it on this task. An ID comes
 * from a project's files, which can be someone else's, so one that a shell could
 * read as more than a word is quoted.
 */
export function tuner_commands(project_id: string, task_id: string): string {
  return [
    "uv tool install harness-tuner",
    `harness-tuner --project-id ${shell_word(project_id)} --task-id ${shell_word(task_id)}`,
  ].join("\n")
}

function shell_word(text: string): string {
  return SAFE_IN_A_SHELL.test(text)
    ? text
    : `'${text.replaceAll("'", `'\\''`)}'`
}
