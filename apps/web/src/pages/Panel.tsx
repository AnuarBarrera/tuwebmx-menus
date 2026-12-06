import { useCallback, useEffect, useState, type FormEvent, type ReactNode } from "react"
import { Link, NavLink, useNavigate } from "react-router-dom"
import {
  api,
  formatMxn,
  loadSession,
  pesosToCentavos,
  timezones,
  weekdays,
  type BusinessProfile,
  type Category,
  type Hour,
  type Membership,
  type PayoutAccount,
} from "../api"
import { AddressPicker } from "../components/AddressPicker"
import { Brand } from "../components/Brand"
import { HourPresets, matchPreset, presetHours } from "../components/HourPresets"
import { MenuImporter } from "../components/MenuImporter"
import { ShareMenu } from "../components/ShareMenu"

type DailyReport = { confirmed_centavos: number; count: number }

/** Sesión del panel: quien no tiene negocio va al alta; quien no tiene sesión, a entrar. */
export function useMembership(): Membership | null {
  const navigate = useNavigate()
  const [membership, setMembership] = useState<Membership | null>(null)
  useEffect(() => {
    loadSession()
      .then((session) => {
        if (!session.membership) navigate("/empezar/negocio", { replace: true })
        else setMembership(session.membership)
      })
      .catch(() => navigate("/entrar", { replace: true }))
  }, [navigate])
  return membership
}

export function PanelLayout({ membership, children }: { membership: Membership | null; children: ReactNode }) {
  const navigate = useNavigate()
  const [isDemo, setIsDemo] = useState(false)
  useEffect(() => {
    if (!membership) return
    api<{ is_demo: boolean }>(`/api/v1/businesses/${membership.business_id}`)
      .then((business) => setIsDemo(business.is_demo))
      .catch(() => setIsDemo(false))
  }, [membership])
  async function logout() {
    try {
      await api("/api/v1/auth/logout", { method: "POST" })
    } finally {
      navigate("/")
    }
  }
  const owner = membership?.role === "owner"
  const links = [
    { to: "/panel", label: "Inicio", show: true, end: true },
    { to: "/panel/caja", label: "Pedidos y caja", show: membership?.role !== "cocina" },
    { to: "/panel/cocina", label: "Cocina", show: membership?.role !== "caja" },
    { to: "/panel/carta", label: "Carta", show: owner },
    { to: "/panel/cobros", label: "Cobros CoDi", show: owner },
    { to: "/panel/negocio", label: "Negocio", show: owner },
  ]
  return (
    <div className="panel">
      {isDemo ? (
        <p className="demo-ribbon">
          <strong>Demo</strong> · Fonda de prueba. Los pedidos se cobran con un CoDi real de $1.00, sin importar el total.
        </p>
      ) : null}
      <header className="panel-head">
        <div className="panel-head-row">
          <Brand />
          <button type="button" className="link-button" onClick={() => void logout()}>Salir</button>
        </div>
        {membership ? <p className="panel-business">{membership.name}</p> : null}
        <nav className="panel-nav" aria-label="Secciones del panel">
          {links.filter((link) => link.show).map((link) => (
            <NavLink key={link.to} to={link.to} end={link.end}>{link.label}</NavLink>
          ))}
        </nav>
      </header>
      <main className="shell panel-main">{membership ? children : <p>Cargando…</p>}</main>
    </div>
  )
}

function Checklist({ items }: { items: { done: boolean; title: string; detail: string; to: string; cta: string }[] }) {
  const pending = items.filter((item) => !item.done).length
  if (pending === 0) return null
  return (
    <section className="checklist" aria-labelledby="checklist-title">
      <h2 id="checklist-title">{pending === 1 ? "Te falta 1 paso" : `Te faltan ${pending} pasos`} para vender en línea</h2>
      <ul>
        {items.map((item) => (
          <li key={item.title} className={item.done ? "done" : ""}>
            <span className="check" aria-hidden="true" />
            <span className="check-text">
              <strong>{item.title}</strong>
              <span>{item.done ? "Listo" : item.detail}</span>
            </span>
            {item.done ? null : <Link className="btn btn-small" to={item.to}>{item.cta}</Link>}
          </li>
        ))}
      </ul>
    </section>
  )
}

export function Dashboard() {
  const membership = useMembership()
  const [profile, setProfile] = useState<BusinessProfile | null>(null)
  const [open, setOpen] = useState<boolean | null>(null)
  const [products, setProducts] = useState(0)
  const [hours, setHours] = useState(0)
  const [payout, setPayout] = useState<{ account: PayoutAccount | null; is_demo: boolean } | null>(null)
  const [today, setToday] = useState<DailyReport | null>(null)
  const [error, setError] = useState("")

  const load = useCallback(async () => {
    if (!membership) return
    const id = membership.business_id
    try {
      const [p, h, menu] = await Promise.all([
        api<BusinessProfile>(`/api/v1/businesses/${id}`),
        api<{ intervals: Hour[] }>(`/api/v1/businesses/${id}/hours`),
        api<{ is_open: boolean; categories: Category[] }>(`/api/v1/public/menus/${membership.slug}`),
      ])
      setProfile(p)
      setHours(h.intervals.length)
      setOpen(menu.is_open)
      setProducts(menu.categories.reduce((sum, c) => sum + c.products.length, 0))
      if (membership.role === "owner") setPayout(await api(`/api/v1/businesses/${id}/payout-account`))
      const date = new Intl.DateTimeFormat("en-CA", { timeZone: p.timezone }).format(new Date())
      setToday(await api<DailyReport>(`/api/v1/businesses/${id}/reports/daily?date=${date}`).catch(() => null))
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "No pudimos cargar tu panel")
    }
  }, [membership])

  useEffect(() => {
    void load()
  }, [load])

  async function toggleClosed() {
    if (!membership || !profile) return
    await api(`/api/v1/businesses/${membership.business_id}`, {
      method: "PATCH",
      body: JSON.stringify({ is_manually_closed: !profile.is_manually_closed }),
    })
    await load()
  }

  const owner = membership?.role === "owner"
  const codiReady = Boolean(payout?.is_demo || payout?.account?.can_charge)

  return (
    <PanelLayout membership={membership}>
      {error ? <p className="error">{error}</p> : null}
      {profile && membership ? (
        <>
          <section className="status-bar">
            <p className={open ? "status status-open" : "status"}>
              {profile.is_manually_closed ? "Cerrado por hoy" : open ? "Abierto: recibiendo pedidos" : "Fuera de horario"}
            </p>
            {owner ? (
              <button type="button" className="quiet" onClick={() => void toggleClosed()}>
                {profile.is_manually_closed ? "Abrir de nuevo" : "Cerrar por hoy"}
              </button>
            ) : null}
          </section>

          {today ? (
            <section className="today">
              <p><span className="today-figure">{formatMxn(today.confirmed_centavos)}</span> cobrado hoy</p>
              <p><span className="today-figure">{today.count}</span> {today.count === 1 ? "pago" : "pagos"} confirmados</p>
            </section>
          ) : null}

          {owner ? (
            <Checklist
              items={[
                { done: products > 0, title: "Tu carta", detail: "Súbela con una foto.", to: "/panel/carta", cta: "Subir carta" },
                { done: hours > 0, title: "Tu horario", detail: "Elige cuándo abres.", to: "/panel/negocio", cta: "Elegir" },
                {
                  done: codiReady,
                  title: "Cobros con CoDi",
                  detail: payout?.account ? "Tu CLABE está en revisión con Banxico." : "Agrega la CLABE donde recibes el dinero.",
                  to: "/panel/cobros",
                  cta: payout?.account ? "Ver estado" : "Agregar CLABE",
                },
              ]}
            />
          ) : null}

          <section>
            <h2 className="section-title">Tu carta en línea</h2>
            <ShareMenu slug={membership.slug} name={membership.name} />
          </section>
        </>
      ) : null}
    </PanelLayout>
  )
}

export function CartaPage() {
  const membership = useMembership()
  const [catalog, setCatalog] = useState<Category[]>([])
  const [notice, setNotice] = useState("")
  const [error, setError] = useState("")
  const [adding, setAdding] = useState(false)
  const [newName, setNewName] = useState("")
  const [newPrice, setNewPrice] = useState("")
  const [newCategory, setNewCategory] = useState("")

  const load = useCallback(async () => {
    if (!membership) return
    const menu = await api<{ categories: Category[] }>(`/api/v1/businesses/${membership.business_id}/catalog`)
    setCatalog(menu.categories)
    setNewCategory((current) => current || menu.categories[0]?.id || "")
  }, [membership])

  useEffect(() => {
    void load()
  }, [load])

  async function toggle(productId: string, disponible: boolean) {
    if (!membership) return
    await api(`/api/v1/businesses/${membership.business_id}/products/${productId}`, {
      method: "PATCH",
      body: JSON.stringify({ disponible }),
    })
    await load()
  }

  async function remove(productId: string, name: string) {
    if (!membership || !window.confirm(`¿Quitar «${name}» de la carta?`)) return
    await api(`/api/v1/businesses/${membership.business_id}/products/${productId}`, { method: "DELETE" })
    await load()
  }

  async function addOne(event: FormEvent) {
    event.preventDefault()
    if (!membership) return
    setError("")
    try {
      let categoryId = newCategory
      if (!categoryId) {
        const created = await api<{ id: string }>(`/api/v1/businesses/${membership.business_id}/categories`, {
          method: "POST",
          body: JSON.stringify({ name: "Platillos" }),
        })
        categoryId = created.id
      }
      await api(`/api/v1/businesses/${membership.business_id}/products`, {
        method: "POST",
        body: JSON.stringify({
          category_id: categoryId,
          name: newName.trim(),
          price_centavos: pesosToCentavos(newPrice),
          publicado: true,
          disponible: true,
        }),
      })
      setNewName("")
      setNewPrice("")
      setAdding(false)
      await load()
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "No se pudo agregar")
    }
  }

  const total = catalog.reduce((sum, category) => sum + category.products.length, 0)

  return (
    <PanelLayout membership={membership}>
      <h1>Tu carta</h1>
      {membership ? (
        <>
          <p className="lede">
            {total === 0 ? "Sube una foto de tu carta y la convertimos en tu menú en línea." : `${total} platillos publicados. Toca un platillo para marcarlo agotado.`}
          </p>
          {notice ? <p className="notice">{notice}</p> : null}
          <MenuImporter
            businessId={membership.business_id}
            compact={total > 0}
            onPublished={(count) => {
              setNotice(`Listo: agregamos ${count} platillos a tu carta.`)
              void load()
            }}
          />
          {catalog.map((category) => (
            <section className="category" key={category.id}>
              <h2>{category.name}</h2>
              {category.products.map((product) => (
                <div className={product.disponible ? "manage-row" : "manage-row off"} key={product.id}>
                  <button
                    type="button"
                    className="manage-toggle"
                    aria-pressed={!product.disponible}
                    onClick={() => void toggle(product.id, !product.disponible)}
                  >
                    <span className="manage-name">{product.name}</span>
                    <span className="manage-state">{product.disponible ? "Disponible" : "Agotado"}</span>
                  </button>
                  <span className="price">{formatMxn(product.price_centavos)}</span>
                  <button type="button" className="chip" onClick={() => void remove(product.id, product.name)}>Quitar</button>
                </div>
              ))}
            </section>
          ))}
          {adding ? (
            <form className="add-one" onSubmit={addOne}>
              <label>Platillo<input value={newName} onChange={(event) => setNewName(event.target.value)} required autoFocus /></label>
              <label>Precio<input inputMode="decimal" value={newPrice} onChange={(event) => setNewPrice(event.target.value)} placeholder="45" required /></label>
              {catalog.length > 1 ? (
                <div className="choices compact" role="radiogroup" aria-label="Categoría">
                  {catalog.map((category) => (
                    <button key={category.id} type="button" role="radio" aria-checked={newCategory === category.id} className="choice" onClick={() => setNewCategory(category.id)}>
                      <strong>{category.name}</strong>
                    </button>
                  ))}
                </div>
              ) : null}
              {error ? <p className="error">{error}</p> : null}
              <div className="actions">
                <button type="submit">Agregar</button>
                <button type="button" className="quiet" onClick={() => setAdding(false)}>Cancelar</button>
              </div>
            </form>
          ) : (
            <button type="button" className="link-button add-link" onClick={() => setAdding(true)}>
              ¿Falta un platillo? Agrégalo a mano
            </button>
          )}
        </>
      ) : null}
    </PanelLayout>
  )
}

export function NegocioPage() {
  const membership = useMembership()
  const [profile, setProfile] = useState<BusinessProfile | null>(null)
  const [name, setName] = useState("")
  const [timezone, setTimezone] = useState(timezones[0])
  const [hours, setHours] = useState<Hour[]>([])
  const [saved, setSaved] = useState("")
  const [error, setError] = useState("")

  const load = useCallback(async () => {
    if (!membership) return
    const [p, h] = await Promise.all([
      api<BusinessProfile>(`/api/v1/businesses/${membership.business_id}`),
      api<{ intervals: Hour[] }>(`/api/v1/businesses/${membership.business_id}/hours`),
    ])
    setProfile(p)
    setName(p.name)
    setTimezone(p.timezone)
    setHours(h.intervals)
  }, [membership])

  useEffect(() => {
    void load()
  }, [load])

  async function patch(body: Record<string, unknown>, message: string) {
    if (!membership) return
    setError("")
    try {
      await api(`/api/v1/businesses/${membership.business_id}`, { method: "PATCH", body: JSON.stringify(body) })
      setSaved(message)
      await load()
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "No se pudo guardar")
    }
  }

  async function putHours(next: Hour[], message: string) {
    if (!membership) return
    setError("")
    try {
      await api(`/api/v1/businesses/${membership.business_id}/hours`, { method: "PUT", body: JSON.stringify({ intervals: next }) })
      setHours(next)
      setSaved(message)
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "No se pudo guardar el horario")
    }
  }

  return (
    <PanelLayout membership={membership}>
      <h1>Tu negocio</h1>
      {saved ? <p className="notice" role="status">{saved}</p> : null}
      {error ? <p className="error">{error}</p> : null}
      {profile ? (
        <>
          <section className="block">
            <h2 className="section-title">Nombre</h2>
            <form className="inline-form" onSubmit={(event) => { event.preventDefault(); void patch({ name }, "Nombre guardado.") }}>
              <input aria-label="Nombre del negocio" value={name} onChange={(event) => setName(event.target.value)} required />
              <button type="submit" disabled={name.trim() === profile.name}>Guardar</button>
            </form>
          </section>

          <section className="block">
            <h2 className="section-title">Ubicación</h2>
            <AddressPicker value={profile.address ?? ""} onPick={(place) => void patch(place, "Dirección guardada.")} />
          </section>

          <section className="block">
            <h2 className="section-title">Horario</h2>
            <HourPresets selected={matchPreset(hours)} onChoose={(preset) => void putHours(presetHours(preset), `Horario: ${preset.title.toLowerCase()}, ${preset.detail}.`)} />
            <details className="custom-hours">
              <summary>Ajustar día por día</summary>
              <div className="stack">
                {weekdays.map((day, weekday) => {
                  const slot = hours.find((hour) => hour.weekday === weekday)
                  return (
                    <div className="day-row" key={day}>
                      <button
                        type="button"
                        className="chip"
                        aria-pressed={Boolean(slot)}
                        onClick={() =>
                          setHours(slot ? hours.filter((hour) => hour.weekday !== weekday) : [...hours, { weekday, opens: "09:00", closes: "18:00" }])
                        }
                      >
                        {day}
                      </button>
                      {slot ? (
                        <>
                          <input type="time" aria-label={`Abre el ${day}`} value={slot.opens} onChange={(event) => setHours(hours.map((hour) => (hour.weekday === weekday ? { ...hour, opens: event.target.value } : hour)))} />
                          <input type="time" aria-label={`Cierra el ${day}`} value={slot.closes} onChange={(event) => setHours(hours.map((hour) => (hour.weekday === weekday ? { ...hour, closes: event.target.value } : hour)))} />
                        </>
                      ) : (
                        <span className="hint">Cerrado</span>
                      )}
                    </div>
                  )
                })}
                <button type="button" onClick={() => void putHours(hours, "Horario guardado.")}>Guardar horario</button>
              </div>
            </details>
          </section>

          <section className="block">
            <h2 className="section-title">Zona horaria</h2>
            <div className="choices compact" role="radiogroup" aria-label="Zona horaria">
              {timezones.map((zone) => (
                <button key={zone} type="button" role="radio" aria-checked={timezone === zone} className="choice" onClick={() => void patch({ timezone: zone }, "Zona horaria guardada.")}>
                  <strong>{zone.replace("America/", "").replace("_", " ")}</strong>
                </button>
              ))}
            </div>
          </section>
        </>
      ) : null}
    </PanelLayout>
  )
}
