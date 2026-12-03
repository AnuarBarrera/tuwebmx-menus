export type Membership = {
  business_id: string
  role: string
  slug: string
  name: string
}

export function readCsrf(): string {
  const row = document.cookie.split("; ").find((part) => part.startsWith("menus_csrf="))
  if (!row) return ""
  return decodeURIComponent(row.slice("menus_csrf=".length))
}

export async function api<T>(path: string, options: RequestInit = {}): Promise<T> {
  const headers = new Headers(options.headers)
  const csrf = readCsrf()
  if (csrf && options.method && options.method !== "GET") {
    headers.set("X-CSRF-Token", csrf)
  }
  if (options.body && !(options.body instanceof FormData) && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json")
  }
  const response = await fetch(path, { ...options, headers, credentials: "include" })
  if (response.status === 204) return undefined as T
  const text = await response.text()
  const body = text ? JSON.parse(text) : null
  if (!response.ok) {
    throw new Error(body?.detail ?? "No se pudo completar la acción")
  }
  return body as T
}

export function pesosToCentavos(value: string): number {
  const normalized = value.trim().replace(",", ".")
  if (!/^\d+(\.\d{1,2})?$/.test(normalized)) {
    throw new Error("Escribe el precio en pesos, con hasta dos decimales")
  }
  const [whole, fraction = ""] = normalized.split(".")
  return Number(whole) * 100 + Number(fraction.padEnd(2, "0"))
}

export function formatMxn(cents: number): string {
  const whole = Math.trunc(Math.abs(cents) / 100)
  const fraction = String(Math.abs(cents) % 100).padStart(2, "0")
  return `$${whole}.${fraction}`
}
