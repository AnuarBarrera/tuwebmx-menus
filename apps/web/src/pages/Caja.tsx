import { useEffect, useState, type FormEvent } from "react"
import { api, formatMxn, pesosToCentavos, type Membership } from "../api"
import { PanelLayout, useMembership } from "./Panel"

type CajaOrder = {
  id: string
  status: string
  total_centavos: number
  customer_alias: string | null
  service_ref: string | null
  created_at: string
  order_number: number
  lines: { name: string; quantity: number }[]
}

const statusLabel: Record<string, string> = {
  awaiting_payment: "Esperando pago",
  paid: "Pagado",
  preparing: "En preparación",
  ready: "Listo",
  completed: "Entregado",
  cancelled: "Cancelado",
}

export function Caja() {
  const membership = useMembership()
  const [businessId, setBusinessId] = useState<string | null>(null)
  const [orders, setOrders] = useState<CajaOrder[]>([])
  const [error, setError] = useState("")
  const [loading, setLoading] = useState(false)
  const [concept, setConcept] = useState("")
  const [cashAmount, setCashAmount] = useState("")
  const [section, setSection] = useState<"pedidos" | "efectivo">("pedidos")

  useEffect(() => {
    api<{ memberships: Membership[] }>("/api/v1/me")
      .then((me) => {
        const first = me.memberships[0]
        if (first) {
          setBusinessId(first.business_id)
        }
      })
      .catch((reason) => setError(reason instanceof Error ? reason.message : "No se pudo cargar la sesión"))
  }, [])

  useEffect(() => {
    if (!businessId) return
    async function load() {
      try {
        const list = await api<CajaOrder[]>(`/api/v1/businesses/${businessId}/orders`)
        setOrders(list)
        setError("")
      } catch (reason) {
        setError(reason instanceof Error ? reason.message : "No se pudieron cargar los pedidos")
      }
    }
    void load()
    const timer = window.setInterval(() => void load(), 4000)
    return () => window.clearInterval(timer)
  }, [businessId])

  async function cashOrder(orderId: string) {
    if (!businessId) return
    setError("")
    setLoading(true)
    try {
      await api(`/api/v1/businesses/${businessId}/orders/${orderId}/cash`, { method: "POST" })
      const list = await api<CajaOrder[]>(`/api/v1/businesses/${businessId}/orders`)
      setOrders(list)
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "No se pudo registrar el efectivo")
    } finally {
      setLoading(false)
    }
  }

  async function cancelOrder(order: CajaOrder) {
    if (!businessId || !window.confirm(`¿Cancelar el pedido #${order.order_number}?`)) return
    setError("")
    setLoading(true)
    try {
      await api(`/api/v1/businesses/${businessId}/orders/${order.id}/transition`, {
        method: "POST",
        body: JSON.stringify({ to_status: "cancelled" }),
      })
      setOrders(await api<CajaOrder[]>(`/api/v1/businesses/${businessId}/orders`))
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "No se pudo cancelar")
    } finally {
      setLoading(false)
    }
  }

  async function registerCashSale(event: FormEvent) {
    event.preventDefault()
    if (!businessId) return
    setError("")
    setLoading(true)
    try {
      const amount_centavos = pesosToCentavos(cashAmount)
      await api(`/api/v1/businesses/${businessId}/cash-sales`, {
        method: "POST",
        body: JSON.stringify({ concept: concept.trim(), amount_centavos }),
      })
      setConcept("")
      setCashAmount("")
      const list = await api<CajaOrder[]>(`/api/v1/businesses/${businessId}/orders`)
      setOrders(list)
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "No se pudo anotar la venta")
    } finally {
      setLoading(false)
    }
  }

  return (
    <PanelLayout membership={membership}>
      <h1>Pedidos y caja</h1>
      <div className="tabs">
        {(["pedidos", "efectivo"] as const).map((item) => (
          <button key={item} type="button" aria-pressed={section === item} onClick={() => setSection(item)}>
            {item === "pedidos" ? "Pedidos de hoy" : "Anotar venta en efectivo"}
          </button>
        ))}
      </div>
      {error ? <p className="error">{error}</p> : null}
      {businessId ? (
        <p className="hint">
          <a href={`/api/v1/businesses/${businessId}/reports/sales.xlsx`}>Descargar ventas (Excel)</a>
        </p>
      ) : null}
      {section === "pedidos" ? (
        <div className="stack">
          {orders.length === 0 ? <p className="empty">Todavía no hay pedidos. Comparte tu carta para recibir el primero.</p> : null}
          {orders.map((order) => (
            <article key={order.id} className={`order-card status-${order.status}`}>
              <div className="order-card-top">
                <span className="order-number">#{order.order_number}</span>
                <span className={`pill pill-${order.status}`}>{statusLabel[order.status] ?? order.status}</span>
              </div>
              <ul className="order-lines">
                {order.lines.map((line, index) => (
                  <li key={`${line.name}-${index}`}><strong>{line.quantity}×</strong> {line.name}</li>
                ))}
              </ul>
              <p className="order-meta">
                {order.customer_alias ?? "Cliente"}
                {order.service_ref ? ` · ${order.service_ref}` : ""} ·{" "}
                {new Date(order.created_at).toLocaleTimeString("es-MX", { timeZone: "America/Mexico_City", hour: "2-digit", minute: "2-digit" })}
                {" · "}<strong className="price">{formatMxn(order.total_centavos)}</strong>
              </p>
              {order.status === "awaiting_payment" ? (
                <div className="actions tight">
                  <button type="button" disabled={loading} onClick={() => void cashOrder(order.id)}>
                    Cobrar {formatMxn(order.total_centavos)} en efectivo
                  </button>
                  <button type="button" className="quiet" disabled={loading} onClick={() => void cancelOrder(order)}>
                    Cancelar
                  </button>
                </div>
              ) : null}
            </article>
          ))}
        </div>
      ) : null}
      {section === "efectivo" ? (
        <form onSubmit={registerCashSale} className="stack">
          <h2>Venta en efectivo sin menú</h2>
          <label>
            Concepto
            <input value={concept} onChange={(event) => setConcept(event.target.value)} required />
          </label>
          <label>
            Monto en pesos
            <input inputMode="decimal" value={cashAmount} onChange={(event) => setCashAmount(event.target.value)} required />
          </label>
          <button type="submit" disabled={loading}>
            {loading ? "Guardando…" : "Registrar venta"}
          </button>
        </form>
      ) : null}
    </PanelLayout>
  )
}