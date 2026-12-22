/** "1 case", "2 cases". For nouns that only take an s. */
export function plural(n: number, noun: string): string {
  return `${n} ${noun}${n === 1 ? "" : "s"}`
}
