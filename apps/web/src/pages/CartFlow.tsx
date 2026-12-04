import { BackLink } from "../BackLink"
import { useEffect, useState, type FormEvent } from "react"
import { useParams } from "react-router-dom"
import { api, formatMxn } from "../api"

type Menu = {
  name: string
  slug: string
  categories: {
    id: string
    name: string
    products: {
      id: string
      name: string
      description: string | null
      price_centavos: number
      disponible: boolean
    }[]
  }[]
}

type OrderLine = {
  product_id: string
  quantity: number
}

type PublicOrder = {
  token: string
  status: string
  order_number: number
  total_centavos: number
  customer_alias: string | null
  service_ref: string | null
  payment: {
    id: string
    status: string
    provider: string
    amount_centavos: number
    simulation: boolean
    real: boolean
    phone_number?: string
  } | null
}

const orderStatusLabel: Record<string, string> = {
  awaiting_payment: "Esperando el pago",
  paid: "Pagado",
  preparing: "En preparación",
  ready: "Listo para recoger",
  completed: "Entregado",
  cancelled: "Cancelado",
}

function paymentMessage(payment: NonNullable<PublicOrder["payment"]>): string {
  const phone = payment.phone_number ? ` al celular ····${payment.phone_number}` : ""
  if (payment.status === "confirmed") return "Pago recibido. Gracias."
  if (payment.simulation) return `Simulación: este importe no se cobra de verdad${phone}.`
  if (payment.status === "unknown") {
    return "Estamos confirmando el cobro con el banco. No lo repitas: si ya autorizaste, se verá aquí."
  }
  if (payment.status === "created") return "Enviando la solicitud CoDi…"
  return `Enviamos una solicitud CoDi${phone}. Ábrela en la app de tu banco y autoriza el pago. Esta pantalla se actualiza sola.`
}

function newIdempotencyKey(): string {
  return crypto.randomUUID()
}

async function refreshPublicOrder(token: string): Promise<PublicOrder | "delivered"> {
  const response = await fetch(`/api/v1/public/orders/${token}`, { credentials: "include" })
  const text = await response.text()
  const body = text ? JSON.parse(text) : null
  if (response.status === 404) {
    if (body?.detail === "pedido entregado") return "delivered"
    throw new Error(body?.detail ?? "Pedido no encontrado")
  }
  if (!response.ok) {
    throw new Error(body?.detail ?? "No se pudo consultar el pedido")
  }
  return body as PublicOrder
}

export function CartFlow() {
  const { slug = "" } = useParams()
  const [menu, setMenu] = useState<Menu | null>(null)
  const [quantities, setQuantities] = useState<Record<string, number>>({})
  const [alias, setAlias] = useState("")
  const [serviceRef, setServiceRef] = useState("")
  const [phone, setPhone] = useState("")
  const [idempotencyKey, setIdempotencyKey] = useState(newIdempotencyKey)
  const [order, setOrder] = useState<PublicOrder | null>(null)
  const [delivered, setDelivered] = useState(false)
  const [error, setError] = useState("")
  const [loading, setLoading] = useState(false)

  useEffect(() => {
    api<Menu>(`/api/v1/public/menus/${slug}`)
      .then(setMenu)
      .catch((reason) => setError(reason instanceof Error ? reason.message : "Menú no encontrado"))
  }, [slug])

  const storageKey = `pedido:${slug}`

  // Al volver a abrir la página se recupera el pedido en curso, para no perder el número.
  useEffect(() => {
    const saved = window.localStorage.getItem(storageKey)
    if (!saved) return
    refreshPublicOrder(saved)
      .then((result) => {
        if (result === "delivered") {
          window.localStorage.removeItem(storageKey)
          setDelivered(true)
        } else {
          setOrder(result)
        }
      })
      .catch(() => window.localStorage.removeItem(storageKey))
  }, [storageKey])

  useEffect(() => {
    if (order?.token) window.localStorage.setItem(storageKey, order.token)
  }, [order?.token, storageKey])

  useEffect(() => {
    const token = order?.token
    if (!token) return
    let cancelled = false
    async function poll(current: string) {
      try {
        const result = await refreshPublicOrder(current)
        if (cancelled) return
        if (result === "delivered") {
          window.localStorage.removeItem(storageKey)
          setDelivered(true)
          setOrder(null)
        } else {
          setOrder(result)
        }
      } catch {
        /* ignore transient poll errors */
      }
    }
    void poll(token)
    const timer = window.setInterval(() => void poll(token), 5000)
    return () => {
      cancelled = true
      window.clearInterval(timer)
    }
  }, [order?.token, storageKey])

  function setQuantity(productId: string, value: number) {
    setQuantities((current) => ({
      ...current,
      [productId]: Math.max(0, value),
    }))
  }

  function cartLines(): OrderLine[] {
    return Object.entries(quantities)
      .filter(([, quantity]) => quantity > 0)
      .map(([product_id, quantity]) => ({ product_id, quantity }))
  }

  async function submitOrder(event: FormEvent) {
    event.preventDefault()
    const lines = cartLines()
    if (lines.length === 0) {
      setError("Agrega al menos un platillo")
      return
    }
    setError("")
    setLoading(true)
    try {
      const created = await api<PublicOrder>(`/api/v1/public/menus/${slug}/orders`, {
        method: "POST",
        headers: { "Idempotency-Key": idempotencyKey },
        body: JSON.stringify({
          lines,
          customer_alias: alias.trim() || undefined,
          service_ref: serviceRef.trim() || undefined,
        }),
      })
      setOrder(created)
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "No se pudo crear el pedido")
    } finally {
      setLoading(false)
    }
  }

  async function startPayment() {
    if (!order) return
    if (!/^\d{10}$/.test(phone)) {
      setError("Escribe un celular de 10 dígitos")
      return
    }
    setError("")
    setLoading(true)
    try {
      const attempt = await api<NonNullable<PublicOrder["payment"]>>(
        `/api/v1/public/orders/${order.token}/payment-attempts`,
        {
          method: "POST",
          body: JSON.stringify({ phone_number: phone }),
        },
      )
      setOrder({ ...order, payment: attempt })
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "No se pudo iniciar el cobro")
    } finally {
      setLoading(false)
    }
  }

  async function simulatePayment() {
    if (!order?.payment) return
    setError("")
    setLoading(true)
    try {
      await api(`/api/v1/public/orders/${order.token}/payment-attempts/${order.payment.id}/simulate`, {
        method: "POST",
      })
      const result = await refreshPublicOrder(order.token)
      if (result === "delivered") {
        setDelivered(true)
        setOrder(null)
      } else {
        setOrder(result)
      }
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "No se pudo simular el pago")
    } finally {
      setLoading(false)
    }
  }

  function resetCart() {
    window.localStorage.removeItem(storageKey)
    setOrder(null)
    setDelivered(false)
    setQuantities({})
    setAlias("")
    setServiceRef("")
    setPhone("")
    setIdempotencyKey(newIdempotencyKey())
  }

  if (delivered) {
    return (
      <main className="menu-page">
        <div className="shell">
          <BackLink to={`/m/${slug}`}>Volver a la carta</BackLink>
          <p>Pedido entregado</p>
        </div>
      </main>
    )
  }

  return (
    <main className="menu-page">
      <div className="shell">
        <BackLink to={`/m/${slug}`}>Volver a la carta</BackLink>
        <h1>{menu?.name ?? "Pedido"}</h1>
        {error ? <p className="error">{error}</p> : null}
        {!order ? (
          <form onSubmit={submitOrder} className="stack">
            {menu?.categories.map((category) => (
              <section className="category" key={category.id}>
                <h2>{category.name}</h2>
                {category.products.map((product) => (
                  <article className={product.disponible ? "product" : "product soldout"} key={product.id}>
                    <div className="row">
                      <strong className="name">{product.name}</strong>
                      <span className="price">{formatMxn(product.price_centavos)}</span>
                    </div>
                    {product.description ? <p>{product.description}</p> : null}
                    {product.disponible ? (
                      <label>
                        Cantidad
                        <input
                          type="number"
                          min={0}
                          value={quantities[product.id] ?? 0}
                          onChange={(event) => setQuantity(product.id, Number(event.target.value))}
                        />
                      </label>
                    ) : (
                      <p>Agotado</p>
                    )}
                  </article>
                ))}
              </section>
            ))}
            <label>
              Alias (opcional)
              <input value={alias} onChange={(event) => setAlias(event.target.value)} />
            </label>
            <label>
              Mesa o recogida (opcional)
              <input value={serviceRef} onChange={(event) => setServiceRef(event.target.value)} />
            </label>
            <button type="submit" disabled={loading || !menu}>
              {loading ? "Enviando…" : "Enviar pedido"}
            </button>
          </form>
        ) : (
          <div className="stack">
            <section className="ticket" aria-label="Tu pedido">
              <p className="ticket-caption">Tu pedido</p>
              <p className="ticket-number">{order.order_number}</p>
              <p className="ticket-status">{orderStatusLabel[order.status] ?? order.status}</p>
              <p className="ticket-total">
                Total <span className="price">{formatMxn(order.total_centavos)}</span>
              </p>
              {order.service_ref ? <p className="ticket-total">{order.service_ref}</p> : null}
            </section>
            {order.status !== "awaiting_payment" && order.status !== "cancelled" ? (
              <p className="pay-state">Dile al personal tu número de pedido cuando lo recojas.</p>
            ) : null}
            {!order.payment || order.payment.status === "failed" || order.payment.status === "expired" ? (
              <>
                {order.payment?.status === "expired" ? <p>La solicitud venció sin pago. Puedes enviar otra.</p> : null}
                {order.payment?.status === "failed" ? <p>No pudimos enviar la solicitud. Intenta de nuevo.</p> : null}
                <label>
                  Celular (10 dígitos)
                  <input
                    inputMode="numeric"
                    maxLength={10}
                    value={phone}
                    onChange={(event) => setPhone(event.target.value.replace(/\D/g, "").slice(0, 10))}
                  />
                </label>
                <button type="button" onClick={() => void startPayment()} disabled={loading}>
                  {order.payment ? "Enviar otra solicitud" : "Pagar con CoDi"}
                </button>
              </>
            ) : (
              <>
                <p className="pay-state">{paymentMessage(order.payment)}</p>
                {order.payment.simulation && order.payment.status !== "confirmed" ? (
                  <button type="button" onClick={() => void simulatePayment()} disabled={loading}>
                    Simular pago
                  </button>
                ) : null}
              </>
            )}
            <button type="button" className="quiet" onClick={resetCart}>
              Nuevo pedido
            </button>
          </div>
        )}
      </div>
    </main>
  )
}