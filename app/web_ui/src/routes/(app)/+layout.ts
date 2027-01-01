import { page_key } from "$lib/utils/page_key"

export const load = (event: Parameters<typeof page_key>[0]) => ({
  page_key: page_key(event),
})
