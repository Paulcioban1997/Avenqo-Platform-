import { readFileSync, writeFileSync } from "fs";

/**
 * Signs the seeded local development user in again (access tokens are short-lived and the browser rotates
 * refresh tokens on its own) and persists the new cookies. Only ever used against a local backend.
 */
export async function refreshSession(apiUrl, sessionPath) {
  const session = JSON.parse(readFileSync(sessionPath, "utf8"));
  const response = await fetch(`${apiUrl}/api/v1/auth/login`, {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify({ email: session.email, password: session.password }),
  });
  if (!response.ok) throw new Error(`session login failed: ${response.status}`);
  for (const header of response.headers.getSetCookie()) {
    const [pair] = header.split(";");
    const index = pair.indexOf("=");
    session.cookies[pair.slice(0, index)] = pair.slice(index + 1);
  }
  writeFileSync(sessionPath, JSON.stringify(session));
  return session;
}
