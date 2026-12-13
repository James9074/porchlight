/** Whether there is a session to end: the server asks for a sign-in at all. */
export async function authOn(): Promise<boolean> {
  if (import.meta.env?.MODE === 'fixture') return false; // made-up data has no sign-in
  try { const r = await fetch('/auth/me', { headers: { Accept: 'application/json' } }); return r.ok && !!((await r.json()) as { auth_enabled?: boolean }).auth_enabled; } catch { return false; }
}
