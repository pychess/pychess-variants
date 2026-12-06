# Sign in with PyChess

Third-party sites can offer **Sign in with PyChess** using the OAuth 2.0 authorization
code flow with S256 PKCE. Choose a client ID, such as your domain, and use an HTTPS
callback on your site. Clients can integrate without registration or a client secret.

1. Generate a fresh PKCE verifier and browser-bound state for each sign-in attempt.
   Send the browser to `https://www.pychess.org/oauth` with these query parameters.

   | Parameter | Value |
   | --- | --- |
   | `client_id` | Your chosen identifier, up to 128 URL-safe characters |
   | `redirect_uri` | Your exact HTTPS callback URL, without a fragment |
   | `response_type` | `code` |
   | `code_challenge` | Base64url-encoded SHA-256 hash of the verifier, without padding |
   | `code_challenge_method` | `S256` |
   | `state` | Your browser-bound state value |

2. Verify `state` when PyChess redirects back with `code` or `error=access_denied`.
   From your server, send `POST https://www.pychess.org/api/token` as
   `application/x-www-form-urlencoded`. Include `grant_type=authorization_code`,
   `code`, `client_id`, the original `redirect_uri`, and `code_verifier`.
   Select `token_endpoint_auth_method=none` if your OAuth library offers that
   setting. Send `client_id` in the form body.
3. Use the returned `access_token` as an `Authorization: Bearer` credential for
   `GET https://www.pychess.org/api/oauth/account`. Link the account using the returned
   stable `id`. Use `username` for display.

Codes expire after two minutes and can be redeemed once. Access tokens expire
after five minutes and grant access to the identity endpoint. Omit `scope` or
send an empty value. This flow issues OAuth access tokens for the account endpoint.
It does not issue OpenID Connect ID tokens or refresh tokens.
