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

export type Hour = { weekday: number; opens: string; closes: string }

export type Product = {
  id: string
  name: string
  description: string | null
  price_centavos: number
  disponible: boolean
}

export type Category = { id: string; name: string; products: Product[] }

export type BusinessProfile = {
  name: string
  slug: string
  timezone: string
  address: string | null
  maps_url: string | null
  is_manually_closed: boolean
}

export type PayoutAccount = {
  alias: string
  legal_name: string
  clabe_last4: string
  entity: "PERSON" | "BUSINESS"
  tax_id: string | null
  registered: boolean
  codi_status: "stored" | "pending" | "processing" | "active" | "error"
  error: string | null
  can_charge: boolean
}

export type Session = { email: string; membership: Membership | null }

export async function loadSession(): Promise<Session> {
  const me = await api<{ user: { email: string }; memberships: Membership[] }>("/api/v1/me")
  return { email: me.user.email, membership: me.memberships[0] ?? null }
}

export const weekdays = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]

export const timezones = [
  "America/Mexico_City",
  "America/Cancun",
  "America/Mazatlan",
  "America/Hermosillo",
  "America/Tijuana",
]

export function browserTimezone(): string {
  const zone = Intl.DateTimeFormat().resolvedOptions().timeZone
  return timezones.includes(zone) ? zone : "America/Mexico_City"
}

export function menuUrl(slug: string): string {
  return `${window.location.origin}/m/${slug}`
}
