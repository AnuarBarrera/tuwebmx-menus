import { useCallback, useEffect, useRef, useState } from "react"
import { api, formatMxn } from "../api"
import { PanelLayout, useMembership } from "./Panel"

type KitchenOrder = {
  id: string
  status: string
  order_number: number
  total_centavos: number
  customer_alias: string | null
  service_ref: string | null
  created_at: string
  lines: { name: string; quantity: number }[]
}

type DailyReport = { date: string; confirmed_centavos: number; count: number }

// Cada estado tiene un solo paso siguiente: es el único que el servidor acepta.
const columns = [
  { status: "paid", title: "Nuevos", action: "Empezar a preparar", to: "preparing" },
  { status: "preparing", title: "En preparación", action: "Marcar listo", to: "ready" },
  { status: "ready", title: "Listos para entregar", action: "Entregado", to: "completed" },
] as const

/** Un solo AudioContext, creado y desbloqueado con el clic del usuario (los navegadores bloquean el sonido sin él). */
function useChime() {
  const context = useRef<AudioContext | null>(null)
  const [on, setOn] = useState(false)

  const play = useCallback(() => {
    const audio = context.current
    if (!audio) return
    const now = audio.currentTime
    for (const [offset, frequency] of [[0, 880], [0.18, 1175]] as const) {
      const oscillator = audio.createOscillator()
      const gain = audio.createGain()
      oscillator.frequency.value = frequency
      gain.gain.setValueAtTime(0.0001, now + offset)
      gain.gain.exponentialRampToValueAtTime(0.25, now + offset + 0.02)
      gain.gain.exponentialRampToValueAtTime(0.0001, now + offset + 0.16)
      oscillator.connect(gain).connect(audio.destination)
      oscillator.start(now + offset)
      oscillator.stop(now + offset + 0.17)
    }
  }, [])

  async function toggle() {
    if (on) {
      setOn(false)
      return
    }
    context.current ??= new AudioContext()
    await context.current.resume()
    setOn(true)
    play()
  }

  return { on, toggle, play }
}

function minutesAgo(iso: string): string {
  const minutes = Math.max(0, Math.round((Date.now() - new Date(iso).getTime()) / 60000))
  return minutes < 1 ? "ahora" : `hace ${minutes} min`
}

export function Kitchen() {
  const membership = useMembership()
  const businessId = membership?.business_id
  const [orders, setOrders] = useState<KitchenOrder[]>([])
  const [report, setReport] = useState<DailyReport | null>(null)
  const [error, setError] = useState("")
  const [busy, setBusy] = useState<string | null>(null)
  const chime = useChime()
  // Solo `play` es estable entre renders; depender del objeto entero reiniciaba el sondeo en cada render.
  const playChime = chime.play
  const seen = useRef<Set<string> | null>(null)
  const chimeOn = useRef(false)
  chimeOn.current = chime.on

  const refresh = useCallback(async () => {
    if (!businessId) return
    try {
      const list = await api<KitchenOrder[]>(`/api/v1/businesses/${businessId}/orders`)
      const active = list.filter((order) => columns.some((column) => column.status === order.status))
      // Suena cuando llega un pedido pagado que no estaba en la lista anterior.
      const fresh = active.filter((order) => order.status === "paid" && seen.current && !seen.current.has(order.id))
      if (fresh.length && chimeOn.current) playChime()
      seen.current = new Set(active.map((order) => order.id))
      setOrders(active)
      setError("")
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "No se pudieron cargar los pedidos")
    }
  }, [businessId, playChime])

  useEffect(() => {
    if (!businessId) return
    void refresh()
    const timer = window.setInterval(() => void refresh(), 4000)
    const date = new Intl.DateTimeFormat("en-CA", { timeZone: "America/Mexico_City" }).format(new Date())
    api<DailyReport>(`/api/v1/businesses/${businessId}/reports/daily?date=${date}`).then(setReport).catch(() => setReport(null))
    return () => window.clearInterval(timer)
  }, [businessId, refresh])

  async function advance(order: KitchenOrder, to: string) {
    if (!businessId) return
    setBusy(order.id)
    setError("")
    try {
      await api(`/api/v1/businesses/${businessId}/orders/${order.id}/transition`, {
        method: "POST",
        body: JSON.stringify({ to_status: to }),
      })
      await refresh()
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "No se pudo actualizar el pedido")
    } finally {
      setBusy(null)
    }
  }

  return (
    <PanelLayout membership={membership}>
      <div className="topbar">
        <h1>Cocina</h1>
        <button type="button" className={chime.on ? "sound on" : "sound quiet"} aria-pressed={chime.on} onClick={() => void chime.toggle()}>
          {chime.on ? "Sonido activado" : "Activar sonido"}
        </button>
      </div>
      <p className="hint">
        {chime.on ? "Sonará cada vez que entre un pedido pagado. Deja esta pantalla abierta." : "Actívalo para escuchar cada pedido pagado nuevo."}
        {report ? ` Hoy: ${formatMxn(report.confirmed_centavos)} en ${report.count} cobros.` : ""}
      </p>
      {error ? <p className="error">{error}</p> : null}
      {orders.length === 0 ? <p className="empty">Sin pedidos por preparar. Los pedidos aparecen aquí en cuanto se pagan.</p> : null}
      <div className="board">
        {columns.map((column) => {
          const list = orders.filter((order) => order.status === column.status)
          if (list.length === 0) return null
          return (
            <section key={column.status} className={`board-col col-${column.status}`}>
              <h2>{column.title} <span className="count">{list.length}</span></h2>
              {list.map((order) => (
                <article key={order.id} className="order-card">
                  <div className="order-card-top">
                    <span className="order-number">#{order.order_number}</span>
                    <span className="hint">{minutesAgo(order.created_at)}</span>
                  </div>
                  <ul className="order-lines">
                    {order.lines.map((line, index) => (
                      <li key={`${line.name}-${index}`}><strong>{line.quantity}×</strong> {line.name}</li>
                    ))}
                  </ul>
                  <p className="order-meta">
                    {order.customer_alias ?? "Cliente"}
                    {order.service_ref ? ` · ${order.service_ref}` : ""} · {formatMxn(order.total_centavos)}
                  </p>
                  <button type="button" disabled={busy === order.id} onClick={() => void advance(order, column.to)}>
                    {busy === order.id ? "Guardando…" : column.action}
                  </button>
                </article>
              ))}
            </section>
          )
        })}
      </div>
      {businessId ? (
        <p className="legal">
          <a href={`/api/v1/businesses/${businessId}/reports/payments.csv`}>Descargar pagos (CSV)</a>
        </p>
      ) : null}
    </PanelLayout>
  )
}
