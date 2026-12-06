import { MenuHeader } from "../components/MenuHeader"
import { useEffect, useState, type FormEvent } from "react"
import { useParams } from "react-router-dom"
import { api, formatMxn } from "../api"

type Menu = {
  name: string
  slug: string
  accepts_codi: boolean
  is_demo: boolean
  demo_charge_centavos: number | null
  is_open: boolean
  is_manually_closed: boolean
  address: string | null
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
  return `Enviamos una solicitud CoDi por ${formatMxn(payment.amount_centavos)}${phone}. Ábrela en la app de tu banco y autoriza el pago. Esta pantalla se actualiza sola.`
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
  const [phone, setPhone] = useState(() => window.localStorage.getItem("celular-codi") ?? "")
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
      window.localStorage.setItem("celular-codi", phone)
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
    setIdempotencyKey(newIdempotencyKey())
  }

  const prices = new Map(menu?.categories.flatMap((category) => category.products.map((product) => [product.id, product.price_centavos] as const)) ?? [])
  const itemCount = Object.values(quantities).reduce((sum, quantity) => sum + quantity, 0)
  const subtotal = Object.entries(quantities).reduce((sum, [id, quantity]) => sum + (prices.get(id) ?? 0) * quantity, 0)

  if (delivered) {
    return (
      <main className="menu-page">
        {menu ? <MenuHeader menu={menu} back={{ to: `/m/${slug}`, label: "Volver a la carta" }} /> : null}
        <div className="shell">
          <p>Pedido entregado</p>
        </div>
      </main>
    )
  }

  return (
    <main className="menu-page">
      {menu ? <MenuHeader menu={menu} back={{ to: `/m/${slug}`, label: "Volver a la carta" }} /> : null}
      <div className="shell">
        {order ? null : <h1 className="page-title">Arma tu pedido</h1>}
        {error ? <p className="error">{error}</p> : null}
        {!order ? (
          <form onSubmit={submitOrder} className="stack order-form">
            {menu && !menu.is_open ? (
              <p className="error">
                {menu.is_manually_closed ? "El negocio cerró por hoy" : "El negocio está fuera de horario"}: puedes ver la carta, pero no
                recibe pedidos en este momento.
              </p>
            ) : null}
            {menu?.categories.map((category) => (
              <section className="category" key={category.id}>
                <h2>{category.name}</h2>
                {category.products.map((product) => {
                  const count = quantities[product.id] ?? 0
                  return (
                    <article className={product.disponible ? (count ? "product picked" : "product") : "product soldout"} key={product.id}>
                      <div className="row">
                        <strong className="name">{product.name}</strong>
                        <span className="price">{formatMxn(product.price_centavos)}</span>
                      </div>
                      {product.description ? <p>{product.description}</p> : null}
                      {product.disponible ? (
                        count === 0 ? (
                          <button type="button" className="add-btn" onClick={() => setQuantity(product.id, 1)}>
                            Agregar
                          </button>
                        ) : (
                          <div className="stepper" role="group" aria-label={`Cantidad de ${product.name}`}>
                            <button type="button" aria-label="Quitar uno" onClick={() => setQuantity(product.id, count - 1)}>−</button>
                            <span aria-live="polite">{count}</span>
                            <button type="button" aria-label="Agregar uno" onClick={() => setQuantity(product.id, count + 1)}>+</button>
                          </div>
                        )
                      ) : (
                        <p>Agotado</p>
                      )}
                    </article>
                  )
                })}
              </section>
            ))}
            <fieldset className="service">
              <legend>¿Cómo lo quieres?</legend>
              <div className="choices compact">
                {["Para comer aquí", "Para llevar"].map((option) => (
                  <button key={option} type="button" role="radio" aria-checked={serviceRef === option} className="choice" onClick={() => setServiceRef(option)}>
                    <strong>{option}</strong>
                  </button>
                ))}
              </div>
            </fieldset>
            <label>
              Tu nombre (opcional, para llamarte)
              <input value={alias} onChange={(event) => setAlias(event.target.value)} autoComplete="given-name" maxLength={40} />
            </label>
            <div className="cart-bar">
              <span>
                {itemCount === 0 ? "Elige tus platillos" : `${itemCount} ${itemCount === 1 ? "platillo" : "platillos"} · `}
                {itemCount ? <strong className="price">{formatMxn(subtotal)}</strong> : null}
              </span>
              <button type="submit" disabled={loading || !menu || !menu.is_open || itemCount === 0}>
                {loading ? "Enviando…" : "Hacer pedido"}
              </button>
            </div>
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
            {menu && !menu.accepts_codi && !order.payment ? (
              order.status === "awaiting_payment" ? (
                <p className="pay-state">Paga en caja y di tu número de pedido. Esta pantalla se actualiza sola.</p>
              ) : null
            ) : order.status === "awaiting_payment" &&
              (!order.payment || order.payment.status === "failed" || order.payment.status === "expired") ? (
              <div className="pay-box">
                {menu?.is_demo ? (
                  <p className="demo-note">
                    Es una demo: aunque tu pedido sume {formatMxn(order.total_centavos)}, te llegará un cobro CoDi real de solo{" "}
                    {formatMxn(menu.demo_charge_centavos ?? 100)}.
                  </p>
                ) : null}
                {order.payment?.status === "expired" ? <p>La solicitud venció sin pago. Puedes enviar otra.</p> : null}
                {order.payment?.status === "failed" ? <p>No pudimos enviar la solicitud. Intenta de nuevo.</p> : null}
                <label>
                  Tu celular ligado a CoDi
                  <input
                    type="tel"
                    autoComplete="tel-national"
                    placeholder="10 dígitos"
                    inputMode="numeric"
                    maxLength={10}
                    value={phone}
                    onChange={(event) => setPhone(event.target.value.replace(/\D/g, "").slice(0, 10))}
                  />
                </label>
                <button type="button" onClick={() => void startPayment()} disabled={loading}>
                  {order.payment
                    ? "Enviar otra solicitud"
                    : menu?.is_demo
                      ? `Pagar ${formatMxn(menu.demo_charge_centavos ?? 100)} de prueba con CoDi`
                      : `Pagar ${formatMxn(order.total_centavos)} con CoDi`}
                </button>
              </div>
            ) : order.payment ? (
              <>
                <p className="pay-state">{paymentMessage(order.payment)}</p>
                {order.payment.simulation && order.payment.status !== "confirmed" ? (
                  <button type="button" onClick={() => void simulatePayment()} disabled={loading}>
                    Simular pago
                  </button>
                ) : null}
              </>
            ) : null}
            <button type="button" className="quiet" onClick={resetCart}>
              Nuevo pedido
            </button>
          </div>
        )}
      </div>
    </main>
  )
}