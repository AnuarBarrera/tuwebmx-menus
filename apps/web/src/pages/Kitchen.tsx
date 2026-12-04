import { BackLink } from "../BackLink"
import { useEffect, useRef, useState } from "react"
import { api, formatMxn, type Membership } from "../api"

type KitchenOrder = {
  id: string
  status: string
  order_number: number
  total_centavos: number
  customer_alias: string | null
  service_ref: string | null
  created_at: string
}

type DailyReport = {
  date: string
  timezone: string
  confirmed_centavos: number
  count: number
}

function mexicoCityDate(): string {
  return new Intl.DateTimeFormat("en-CA", {
    timeZone: "America/Mexico_City",
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  }).format(new Date())
}

function beep() {
  const context = new AudioContext()
  const oscillator = context.createOscillator()
  const gain = context.createGain()
  oscillator.connect(gain)
  gain.connect(context.destination)
  oscillator.frequency.value = 880
  gain.gain.value = 0.15
  oscillator.start()
  setTimeout(() => {
    oscillator.stop()
    void context.close()
  }, 180)
}

export function Kitchen() {
  const [businessId, setBusinessId] = useState<string | null>(null)
  const [orders, setOrders] = useState<KitchenOrder[]>([])
  const [report, setReport] = useState<DailyReport | null>(null)
  const [error, setError] = useState("")
  const [alertsOn, setAlertsOn] = useState(false)
  const seenIds = useRef<Set<string>>(new Set())
  const alertsOnRef = useRef(false)
  const ordersHydrated = useRef(false)

  useEffect(() => {
    alertsOnRef.current = alertsOn
  }, [alertsOn])

  useEffect(() => {
    api<{ memberships: Membership[] }>("/api/v1/me")
      .then((me) => {
        const first = me.memberships[0]
        if (first) setBusinessId(first.business_id)
      })
      .catch((reason) => setError(reason instanceof Error ? reason.message : "No se pudo cargar la sesión"))
  }, [])

  useEffect(() => {
    if (!businessId) return
    const date = mexicoCityDate()

    async function refresh() {
      try {
        const [orderList, daily] = await Promise.all([
          api<KitchenOrder[]>(`/api/v1/businesses/${businessId}/orders`),
          api<DailyReport>(`/api/v1/businesses/${businessId}/reports/daily?date=${date}`),
        ])
        for (const item of orderList) {
          if (!seenIds.current.has(item.id)) {
            seenIds.current.add(item.id)
            if (alertsOnRef.current && ordersHydrated.current) {
              beep()
            }
          }
        }
        ordersHydrated.current = true
        setOrders(orderList)
        setReport(daily)
        setError("")
      } catch (reason) {
        setError(reason instanceof Error ? reason.message : "No se pudieron cargar los pedidos")
      }
    }

    void refresh()
    const timer = window.setInterval(() => void refresh(), 4000)
    return () => window.clearInterval(timer)
  }, [businessId])

  async function transition(orderId: string, to_status: string) {
    if (!businessId) return
    setError("")
    try {
      await api(`/api/v1/businesses/${businessId}/orders/${orderId}/transition`, {
        method: "POST",
        body: JSON.stringify({ to_status }),
      })
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "No se pudo actualizar el pedido")
    }
  }

  function nextAction(status: string): { label: string; to: string } | null {
    if (status === "paid") return { label: "Preparar", to: "preparing" }
    if (status === "preparing") return { label: "Listo", to: "ready" }
    return null
  }

  function canMarkDelivered(status: string): boolean {
    return status === "paid" || status === "preparing" || status === "ready"
  }

  if (!businessId && !error) {
    return (
      <main className="shell">
        <p>Cargando…</p>
      </main>
    )
  }

  return (
    <main className="shell">
      <BackLink to="/panel">Volver al panel</BackLink>
      <div className="topbar">
        <h1>Cocina</h1>
        <button type="button" onClick={() => setAlertsOn(true)}>
          Activar aviso
        </button>
      </div>
      {error ? <p className="error">{error}</p> : null}
      {report ? (
        <p>
          Corte del día ({report.date}): {formatMxn(report.confirmed_centavos)} · {report.count} cobros confirmados
        </p>
      ) : null}
      {businessId ? (
        <p>
          <a href={`/api/v1/businesses/${businessId}/reports/payments.csv`}>Descargar pagos CSV</a>
        </p>
      ) : null}
      <div className="stack">
        {orders.length === 0 ? <p>Sin pedidos activos.</p> : null}
        {orders.map((order) => {
          const action = nextAction(order.status)
          return (
            <article key={order.id} className="product">
              <div className="row">
                <strong>
                  #{order.order_number} · {order.customer_alias ?? "Cliente"} · {order.service_ref ?? "—"}
                </strong>
                <span className="price">{formatMxn(order.total_centavos)}</span>
              </div>
              <p>
                {order.status} · {new Date(order.created_at).toLocaleString("es-MX", { timeZone: "America/Mexico_City" })}
              </p>
              {action ? (
                <button type="button" onClick={() => void transition(order.id, action.to)}>
                  {action.label}
                </button>
              ) : null}
              {canMarkDelivered(order.status) ? (
                <button type="button" onClick={() => void transition(order.id, "completed")}>
                  Entregada
                </button>
              ) : null}
            </article>
          )
        })}
      </div>
    </main>
  )
}