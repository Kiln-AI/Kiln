import { redirect } from "@sveltejs/kit"

/** Sends a link to a page's old path to its new one, with its query string. */
export function redirect_moved_page(new_path: string, url: URL): never {
  redirect(308, new_path + url.search)
}
