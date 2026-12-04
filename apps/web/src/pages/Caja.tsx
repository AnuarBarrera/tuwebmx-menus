import { BackLink } from "../BackLink"
import { useEffect, useState, type FormEvent } from "react"
import { api, formatMxn, pesosToCentavos, type Membership } from "../api"

type CajaOrder = {
  id: string
  status: string
  total_centavos: number
  customer_alias: string | null
  service_ref: string | null
  created_at: string
  order_number: number
}

type PayoutAccountBody = {
  alias: string
  legal_name: string
  clabe: string
  entity: "PERSON" | "BUSINESS"
  tax_id?: string
}

export function PayoutAccount({ businessId }: { businessId: string }) {
  const [alias, setAlias] = useState("")
  const [legalName, setLegalName] = useState("")
  const [clabe, setClabe] = useState("")
  const [entity, setEntity] = useState<"PERSON" | "BUSINESS">("PERSON")
  const [taxId, setTaxId] = useState("")
  const [error, setError] = useState("")
  const [saved, setSaved] = useState(false)
  const [loading, setLoading] = useState(false)

  async function submit(event: FormEvent) {
    event.preventDefault()
    setError("")
    setSaved(false)
    setLoading(true)
    const body: PayoutAccountBody = {
      alias: alias.trim(),
      legal_name: legalName.trim(),
      clabe: clabe.trim(),
      entity,
    }
    const rfc = taxId.trim()
    if (rfc) body.tax_id = rfc
    try {
      await api(`/api/v1/businesses/${businessId}/payout-account`, {
        method: "PUT",
        body: JSON.stringify(body),
      })
      setSaved(true)
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "No se pudo guardar la CLABE")
    } finally {
      setLoading(false)
    }
  }

  return (
    <form onSubmit={submit} className="stack">
      <h2>Cuenta de cobro (CLABE)</h2>
      {error ? <p className="error">{error}</p> : null}
      {saved ? <p>Cuenta guardada.</p> : null}
      <label>
        Alias
        <input value={alias} onChange={(event) => setAlias(event.target.value)} required />
      </label>
      <label>
        Nombre o razón social
        <input value={legalName} onChange={(event) => setLegalName(event.target.value)} required />
      </label>
      <label>
        CLABE (18 dígitos)
        <input
          inputMode="numeric"
          value={clabe}
          onChange={(event) => setClabe(event.target.value.replace(/\D/g, "").slice(0, 18))}
          required
        />
      </label>
      <label>
        Tipo de titular
        <select value={entity} onChange={(event) => setEntity(event.target.value as "PERSON" | "BUSINESS")}>
          <option value="PERSON">Persona física</option>
          <option value="BUSINESS">Persona moral</option>
        </select>
      </label>
      <label>
        RFC (opcional)
        <input value={taxId} onChange={(event) => setTaxId(event.target.value)} />
      </label>
      <button type="submit" disabled={loading}>
        {loading ? "Guardando…" : "Guardar CLABE"}
      </button>
    </form>
  )
}

export function Caja() {
  const [businessId, setBusinessId] = useState<string | null>(null)
  const [role, setRole] = useState<string | null>(null)
  const [orders, setOrders] = useState<CajaOrder[]>([])
  const [error, setError] = useState("")
  const [loading, setLoading] = useState(false)
  const [concept, setConcept] = useState("")
  const [cashAmount, setCashAmount] = useState("")
  const [section, setSection] = useState<"pedidos" | "efectivo" | "clabe">("pedidos")

  useEffect(() => {
    api<{ memberships: Membership[] }>("/api/v1/me")
      .then((me) => {
        const first = me.memberships[0]
        if (first) {
          setBusinessId(first.business_id)
          setRole(first.role)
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
        <h1>Caja</h1>
      </div>
      <div className="tabs">
        {(["pedidos", "efectivo", "clabe"] as const).map((item) => (
          <button key={item} type="button" aria-pressed={section === item} onClick={() => setSection(item)}>
            {item === "pedidos" ? "Pedidos" : item === "efectivo" ? "Venta en efectivo" : "CLABE"}
          </button>
        ))}
      </div>
      {error ? <p className="error">{error}</p> : null}
      {businessId ? (
        <p>
          <a href={`/api/v1/businesses/${businessId}/reports/sales.xlsx`}>Descargar ventas (Excel)</a>
        </p>
      ) : null}
      {section === "pedidos" ? (
        <div className="stack">
          {orders.length === 0 ? <p>Sin pedidos.</p> : null}
          {orders.map((order) => (
            <article key={order.id} className="product">
              <div className="row">
                <strong>
                  #{order.order_number} · {order.customer_alias ?? "Cliente"} · {order.service_ref ?? "—"}
                </strong>
                <span className="price">{formatMxn(order.total_centavos)}</span>
              </div>
              <p>
                {order.status} ·{" "}
                {new Date(order.created_at).toLocaleString("es-MX", { timeZone: "America/Mexico_City" })}
              </p>
              {order.status === "awaiting_payment" ? (
                <button type="button" disabled={loading} onClick={() => void cashOrder(order.id)}>
                  Cobrar en efectivo
                </button>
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
      {section === "clabe" && businessId && role === "owner" ? <PayoutAccount businessId={businessId} /> : null}
      {section === "clabe" && businessId && role !== "owner" ? (
        <p>Solo el propietario puede configurar la CLABE.</p>
      ) : null}
    </main>
  )
}