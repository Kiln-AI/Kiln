# Verify Kiln Copilot API Key

**GET /api/provider/verify_kiln_copilot_api_key**

**Tags:** Providers & Models

Verify the stored Kiln Copilot API key against the Kiln server.

Returns `{is_valid: bool}`. `false` means that no key is stored, or that
the server rejected it (401/403). A rejected key is cleared from local
config so subsequent flows fall back to the connect screen instead of
silently using a dead key.

Returns 502 when the server can't be reached or can't answer. The check
then says nothing about the key, which stays in place.

## Responses

### 200 OK

Successful Response
