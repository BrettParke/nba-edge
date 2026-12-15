export async function fetchJson<T>(path: string): Promise<T> {
  const res = await fetch(path);
  if (!res.ok) {
    throw new Error(`HTTP ${res.status}: ${await res.text()}`);
  }
  return res.json() as Promise<T>;
}

export async function postRefresh(): Promise<Record<string, unknown>> {
  const res = await fetch("/api/refresh", { method: "POST" });
  if (!res.ok) {
    throw new Error(`Refresh failed (${res.status})`);
  }
  return res.json() as Promise<Record<string, unknown>>;
}
