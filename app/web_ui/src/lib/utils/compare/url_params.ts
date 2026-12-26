/** An empty value takes the parameter out. */
export function set_or_delete(
  params: URLSearchParams,
  key: string,
  value: string,
) {
  if (value) {
    params.set(key, value)
  } else {
    params.delete(key)
  }
}
