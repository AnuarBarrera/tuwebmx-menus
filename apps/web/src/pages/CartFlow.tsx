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
    phone_number?: string
  } | null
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

  useEffect(() => {
    const token = order?.token
    if (!token) return
    let cancelled = false
    async function poll(current: string) {
      try {
        const result = await refreshPublicOrder(current)
        if (cancelled) return
        if (result === "delivered") {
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
  }, [order?.token])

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
          <p>Pedido entregado</p>
        </div>
      </main>
    )
  }

  return (
    <main className="menu-page">
      <div className="shell">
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
            <p>
              Número de orden: <strong>{order.order_number}</strong>
            </p>
            <p>
              Total del servidor: <span className="price">{formatMxn(order.total_centavos)}</span>
            </p>
            <p>Estado: {order.status}</p>
            {!order.payment ? (
              <>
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
                  Iniciar cobro
                </button>
              </>
            ) : (
              <>
                <p>Notificación CoDi {order.payment.simulation ? "(simulación)" : ""}</p>
                {order.payment.phone_number ? <p>Teléfono: ····{order.payment.phone_number}</p> : null}
                {order.payment.status !== "confirmed" ? (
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