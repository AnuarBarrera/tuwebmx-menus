import { useEffect, useState, type FormEvent } from "react"
import { Link, Navigate, Route, Routes, useNavigate, useParams } from "react-router-dom"
import { api, formatMxn, pesosToCentavos, type Membership } from "./api"
import { BackLink } from "./BackLink"
import { Caja } from "./pages/Caja"
import { CartFlow } from "./pages/CartFlow"
import { ImportMenu } from "./pages/ImportMenu"
import { Kitchen } from "./pages/Kitchen"
import { Privacidad } from "./pages/Privacidad"

type AuthResponse = { user: { email: string }; csrf_token: string }
type Menu = {
  name: string
  slug: string
  address: string | null
  maps_url: string | null
  is_open: boolean
  is_manually_closed: boolean
  hours: { weekday: number; opens: string; closes: string }[]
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

const days = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]
const zones = [
  "America/Mexico_City",
  "America/Cancun",
  "America/Mazatlan",
  "America/Hermosillo",
  "America/Tijuana",
]

function useDemoEnabled(): boolean {
  const [enabled, setEnabled] = useState(false)
  useEffect(() => {
    api<{ enabled: boolean }>("/api/v1/auth/demo")
      .then((status) => setEnabled(status.enabled))
      .catch(() => setEnabled(false))
  }, [])
  return enabled
}

function DemoButton({ className = "btn btn-quiet" }: { className?: string }) {
  const navigate = useNavigate()
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState("")

  async function start() {
    setBusy(true)
    setError("")
    try {
      await api("/api/v1/auth/demo", { method: "POST" })
      navigate("/panel")
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "No se pudo abrir la demo")
      setBusy(false)
    }
  }

  return (
    <>
      <button type="button" className={className} onClick={() => void start()} disabled={busy}>
        {busy ? "Preparando la demo…" : "Probar la demo"}
      </button>
      {error ? <p className="error">{error}</p> : null}
    </>
  )
}

function DemoAlt() {
  if (!useDemoEnabled()) return null
  return (
    <div className="demo-alt">
      <p>¿Solo quieres verlo funcionar?</p>
      <DemoButton />
    </div>
  )
}

function HomeDemo() {
  return useDemoEnabled() ? <DemoButton /> : null
}

function Brand() {
  return <Link className="brand" to="/">TuWebMX Menús</Link>
}

function Home() {
  return (
    <>
      <div className="home-strip" aria-hidden="true" />
      <main className="shell home">
        <p className="brand">TuWebMX Menús</p>
        <h1>Tu carta en línea, con pago CoDi.</h1>
        <p className="lede">
          Publica tu carta y compártela. Tus clientes piden y pagan desde el celular, sin crear una cuenta.
        </p>
        <div className="actions">
          <Link className="btn" to="/crear-cuenta">Crear cuenta</Link>
          <Link className="btn btn-quiet" to="/entrar">Entrar</Link>
          <HomeDemo />
        </div>
        <ol className="steps">
          <li>
            <strong>Sube la foto de tu carta</strong>
            <span>Revisas el borrador y corriges precios antes de publicar.</span>
          </li>
          <li>
            <strong>Comparte tu enlace</strong>
            <span>El cliente elige, y el servidor calcula el total.</span>
          </li>
          <li>
            <strong>Cobra con CoDi</strong>
            <span>El dinero cae en la CLABE de tu negocio y ves cada entrada en caja.</span>
          </li>
        </ol>
      </main>
    </>
  )
}

function AuthForm({ mode }: { mode: "login" | "register" }) {
  const navigate = useNavigate()
  const [email, setEmail] = useState("")
  const [password, setPassword] = useState("")
  const [error, setError] = useState("")

  async function submit(event: FormEvent) {
    event.preventDefault()
    setError("")
    try {
      await api<AuthResponse>(mode === "login" ? "/api/v1/auth/login" : "/api/v1/auth/register", {
        method: "POST",
        body: JSON.stringify({ email, password }),
      })
      navigate("/panel")
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "No se pudo entrar")
    }
  }

  return (
    <main className="shell">
      <Brand />
      <h1>{mode === "login" ? "Entrar" : "Crear cuenta"}</h1>
      <form onSubmit={submit}>
        <label>
          Correo
          <input type="email" autoComplete="email" value={email} onChange={(event) => setEmail(event.target.value)} required />
        </label>
        <label>
          Contraseña
          <input
            type="password"
            autoComplete={mode === "login" ? "current-password" : "new-password"}
            value={password}
            onChange={(event) => setPassword(event.target.value)}
            minLength={10}
            required
          />
        </label>
        {error ? <p className="error">{error}</p> : null}
        <button type="submit">{mode === "login" ? "Entrar" : "Crear cuenta"}</button>
      </form>
      <DemoAlt />
      {mode === "register" ? <p className="legal"><Link to="/privacidad">Aviso de privacidad</Link></p> : null}
    </main>
  )
}

function PublicMenu() {
  const { slug = "" } = useParams()
  const [menu, setMenu] = useState<Menu | null>(null)
  const [error, setError] = useState("")

  useEffect(() => {
    api<Menu>(`/api/v1/public/menus/${slug}`)
      .then(setMenu)
      .catch((reason) => setError(reason instanceof Error ? reason.message : "Menú no encontrado"))
  }, [slug])

  return (
    <main className="menu-page">
      <div className="shell">
        <BackLink>Volver</BackLink>
        {error ? <p>{error}</p> : null}
        {menu ? (
          <>
            <p className={menu.is_open ? "status status-open" : "status"}>
              {menu.is_manually_closed ? "Cerrado por hoy" : menu.is_open ? "Abierto ahora" : "Cerrado ahora"}
            </p>
            <h1>{menu.name}</h1>
            {menu.address ? <p className="place">{menu.address}</p> : null}
            <div className="actions">
              <Link className="btn" to={`/m/${menu.slug}/pedir`}>Hacer un pedido</Link>
              {menu.maps_url ? <a className="btn btn-quiet" href={menu.maps_url}>Cómo llegar</a> : null}
            </div>
            <section className="hours">
              {days.map((day, weekday) => {
                const slots = menu.hours.filter((hour) => hour.weekday === weekday)
                if (slots.length === 0) return null
                return (
                  <p key={day}>
                    {day}: {slots.map((slot) => `${slot.opens}–${slot.closes}`).join(", ")}
                  </p>
                )
              })}
            </section>
            {menu.categories.map((category) => (
              <section className="category" key={category.id}>
                <h2>{category.name}</h2>
                {category.products.map((product) => (
                  <article className={product.disponible ? "product" : "product soldout"} key={product.id}>
                    <div className="row">
                      <strong className="name">{product.name}</strong>
                      <span className="price">{formatMxn(product.price_centavos)}</span>
                    </div>
                    {product.description ? <p>{product.description}</p> : null}
                    {product.disponible ? null : <p>Agotado</p>}
                  </article>
                ))}
              </section>
            ))}
            <p className="legal"><Link to="/privacidad">Aviso de privacidad</Link></p>
          </>
        ) : null}
      </div>
    </main>
  )
}

function Panel() {
  const navigate = useNavigate()
  const [memberships, setMemberships] = useState<Membership[] | null>(null)
  const [section, setSection] = useState<"negocio" | "horarios" | "carta">("negocio")
  const [error, setError] = useState("")
  const [catalog, setCatalog] = useState<Menu["categories"]>([])
  const [hours, setHours] = useState<{ weekday: number; opens: string; closes: string }[]>([])
  const [closed, setClosed] = useState(false)
  const [name, setName] = useState("")
  const [timezone, setTimezone] = useState(zones[0])
  const [address, setAddress] = useState("")
  const [mapsUrl, setMapsUrl] = useState("")
  const [categoryName, setCategoryName] = useState("")
  const [productName, setProductName] = useState("")
  const [price, setPrice] = useState("")
  const [categoryId, setCategoryId] = useState("")

  const business = memberships?.[0]

  async function load() {
    try {
      const me = await api<{ memberships: Membership[] }>("/api/v1/me")
      setMemberships(me.memberships)
      const current = me.memberships[0]
      if (!current) return
      const profile = await api<{ name: string; timezone: string; address: string | null; maps_url: string | null; is_manually_closed: boolean }>(
        `/api/v1/businesses/${current.business_id}`,
      )
      setName(profile.name)
      setTimezone(profile.timezone)
      setAddress(profile.address ?? "")
      setMapsUrl(profile.maps_url ?? "")
      setClosed(profile.is_manually_closed)
      const hourBody = await api<{ intervals: { weekday: number; opens: string; closes: string }[] }>(
        `/api/v1/businesses/${current.business_id}/hours`,
      )
      setHours(hourBody.intervals)
      const menu = await api<{ categories: Menu["categories"] }>(`/api/v1/businesses/${current.business_id}/catalog`)
      setCatalog(menu.categories)
      setCategoryId(menu.categories[0]?.id ?? "")
    } catch {
      navigate("/entrar")
    }
  }

  useEffect(() => {
    void load()
  }, [])

  async function createBusiness(event: FormEvent) {
    event.preventDefault()
    setError("")
    try {
      await api("/api/v1/businesses", {
        method: "POST",
        body: JSON.stringify({ name, timezone, address, maps_url: mapsUrl }),
      })
      await load()
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "No se pudo crear el negocio")
    }
  }

  async function saveProfile(event: FormEvent) {
    event.preventDefault()
    if (!business) return
    setError("")
    try {
      await api(`/api/v1/businesses/${business.business_id}`, {
        method: "PATCH",
        body: JSON.stringify({
          name,
          timezone,
          address,
          maps_url: mapsUrl,
          is_manually_closed: closed,
        }),
      })
      await load()
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "No se pudo guardar")
    }
  }

  async function saveHours(event: FormEvent) {
    event.preventDefault()
    if (!business) return
    setError("")
    try {
      await api(`/api/v1/businesses/${business.business_id}/hours`, {
        method: "PUT",
        body: JSON.stringify({ intervals: hours }),
      })
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "No se pudieron guardar los horarios")
    }
  }

  async function addCategory(event: FormEvent) {
    event.preventDefault()
    if (!business) return
    setError("")
    try {
      await api(`/api/v1/businesses/${business.business_id}/categories`, {
        method: "POST",
        body: JSON.stringify({ name: categoryName }),
      })
      setCategoryName("")
      await load()
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "No se pudo crear la categoría")
    }
  }

  async function addProduct(event: FormEvent) {
    event.preventDefault()
    if (!business || !categoryId) return
    setError("")
    try {
      await api(`/api/v1/businesses/${business.business_id}/products`, {
        method: "POST",
        body: JSON.stringify({
          category_id: categoryId,
          name: productName,
          price_centavos: pesosToCentavos(price),
          publicado: true,
          disponible: true,
        }),
      })
      setProductName("")
      setPrice("")
      await load()
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "No se pudo crear el producto")
    }
  }

  async function toggle(productId: string, disponible: boolean) {
    if (!business) return
    await api(`/api/v1/businesses/${business.business_id}/products/${productId}`, {
      method: "PATCH",
      body: JSON.stringify({ disponible }),
    })
    await load()
  }

  if (memberships === null) return <main className="shell"><p>Cargando…</p></main>
  if (!business) {
    return (
      <main className="shell">
        <Brand />
        <h1>Tu negocio</h1>
        <form onSubmit={createBusiness}>
          <label>Nombre<input value={name} onChange={(event) => setName(event.target.value)} required /></label>
          <label>
            Zona horaria
            <select value={timezone} onChange={(event) => setTimezone(event.target.value)}>
              {zones.map((zone) => <option key={zone}>{zone}</option>)}
            </select>
          </label>
          <label>Dirección<input value={address} onChange={(event) => setAddress(event.target.value)} /></label>
          <label>Enlace de Maps<input value={mapsUrl} onChange={(event) => setMapsUrl(event.target.value)} /></label>
          {error ? <p className="error">{error}</p> : null}
          <button type="submit">Crear negocio</button>
        </form>
      </main>
    )
  }

  return (
    <main className="shell">
      <Brand />
      <div className="topbar">
        <h1>{business.name}</h1>
        <span className="tabs">
          <Link to={`/m/${business.slug}`}>Ver menú</Link>
          <Link to="/panel/importar">Importar</Link>
          <Link to="/panel/caja">Caja</Link>
          <Link to="/panel/cocina">Cocina</Link>
        </span>
      </div>
      <div className="tabs">
        {(["negocio", "horarios", "carta"] as const).map((item) => (
          <button key={item} type="button" aria-pressed={section === item} onClick={() => setSection(item)}>
            {item}
          </button>
        ))}
      </div>
      {error ? <p className="error">{error}</p> : null}
      {section === "negocio" ? (
        <form onSubmit={saveProfile}>
          <label>Nombre<input value={name} onChange={(event) => setName(event.target.value)} required /></label>
          <label>
            Zona horaria
            <select value={timezone} onChange={(event) => setTimezone(event.target.value)}>
              {zones.map((zone) => <option key={zone}>{zone}</option>)}
            </select>
          </label>
          <label>Dirección<input value={address} onChange={(event) => setAddress(event.target.value)} /></label>
          <label>Enlace de Maps<input value={mapsUrl} onChange={(event) => setMapsUrl(event.target.value)} /></label>
          <label>
            <span>
              <input type="checkbox" checked={closed} onChange={(event) => setClosed(event.target.checked)} /> Cerrado manualmente
            </span>
          </label>
          <button type="submit">Guardar negocio</button>
        </form>
      ) : null}
      {section === "horarios" ? (
        <form onSubmit={saveHours}>
          {hours.map((hour, index) => (
            <div className="row" key={`${hour.weekday}-${index}`}>
              <select
                value={hour.weekday}
                onChange={(event) => setHours(hours.map((item, itemIndex) => itemIndex === index ? { ...item, weekday: Number(event.target.value) } : item))}
              >
                {days.map((day, weekday) => <option value={weekday} key={day}>{day}</option>)}
              </select>
              <input value={hour.opens} onChange={(event) => setHours(hours.map((item, itemIndex) => itemIndex === index ? { ...item, opens: event.target.value } : item))} />
              <input value={hour.closes} onChange={(event) => setHours(hours.map((item, itemIndex) => itemIndex === index ? { ...item, closes: event.target.value } : item))} />
            </div>
          ))}
          <button
            className="quiet"
            type="button"
            onClick={() => setHours([...hours, { weekday: 0, opens: "09:00", closes: "18:00" }])}
          >
            Agregar horario
          </button>
          <button type="submit">Guardar horarios</button>
        </form>
      ) : null}
      {section === "carta" ? (
        <div className="stack">
          <form onSubmit={addCategory}>
            <label>Nueva categoría<input value={categoryName} onChange={(event) => setCategoryName(event.target.value)} required /></label>
            <button type="submit">Agregar categoría</button>
          </form>
          <form onSubmit={addProduct}>
            <label>
              Categoría
              <select value={categoryId} onChange={(event) => setCategoryId(event.target.value)}>
                {catalog.map((category) => <option value={category.id} key={category.id}>{category.name}</option>)}
              </select>
            </label>
            <label>Platillo<input value={productName} onChange={(event) => setProductName(event.target.value)} required /></label>
            <label>Precio en pesos<input inputMode="decimal" value={price} onChange={(event) => setPrice(event.target.value)} required /></label>
            <button type="submit">Publicar platillo</button>
          </form>
          {catalog.map((category) => (
            <section key={category.id}>
              <h2>{category.name}</h2>
              {category.products.map((product) => (
                <div className="row" key={product.id}>
                  <span>{product.name} · {formatMxn(product.price_centavos)}</span>
                  <button type="button" onClick={() => toggle(product.id, !product.disponible)}>
                    {product.disponible ? "Marcar agotado" : "Reponer"}
                  </button>
                </div>
              ))}
            </section>
          ))}
        </div>
      ) : null}
    </main>
  )
}

export default function App() {
  return (
    <Routes>
      <Route path="/" element={<Home />} />
      <Route path="/entrar" element={<AuthForm mode="login" />} />
      <Route path="/crear-cuenta" element={<AuthForm mode="register" />} />
      <Route path="/panel" element={<Panel />} />
      <Route path="/panel/importar" element={<ImportMenu />} />
      <Route path="/panel/caja" element={<Caja />} />
      <Route path="/panel/cocina" element={<Kitchen />} />
      <Route path="/m/:slug" element={<PublicMenu />} />
      <Route path="/m/:slug/pedir" element={<CartFlow />} />
      <Route path="/privacidad" element={<Privacidad />} />
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  )
}
