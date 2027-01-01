import { onDestroy } from "svelte"
import { navigating } from "$app/stores"

/**
 * Call it while a page is set up. The function it returns says whether the person
 * has left the page: from the click on a link, so also while the page is still
 * there because the next one hasn't loaded.
 */
export function track_leaving(): () => boolean {
  let left = false
  // The store starts with the navigation that opens this page.
  let arriving = true
  const unsubscribe = navigating.subscribe((navigation) => {
    left = !arriving && navigation !== null
  })
  arriving = false
  onDestroy(() => {
    unsubscribe()
    left = true
  })
  return () => left
}
