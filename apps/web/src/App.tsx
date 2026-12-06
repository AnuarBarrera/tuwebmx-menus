import { useEffect, useState } from "react"
import { Link, Navigate, Route, Routes, useParams } from "react-router-dom"
import { api, formatMxn, weekdays, type Category, type Hour } from "./api"
import { MenuHeader } from "./components/MenuHeader"
import { Acceso } from "./pages/Acceso"
import { Caja } from "./pages/Caja"
import { CartFlow } from "./pages/CartFlow"
import { Cobros } from "./pages/Cobros"
import { Home } from "./pages/Home"
import { Kitchen } from "./pages/Kitchen"
import { Onboarding } from "./pages/Onboarding"
import { CartaPage, Dashboard, NegocioPage } from "./pages/Panel"
import { Privacidad } from "./pages/Privacidad"

type Menu = {
  name: string
  slug: string
  address: string | null
  maps_url: string | null
  is_open: boolean
  is_manually_closed: boolean
  accepts_codi: boolean
  is_demo: boolean
  demo_charge_centavos: number | null
  hours: Hour[]
  categories: Category[]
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
      {menu ? <MenuHeader menu={menu} /> : null}
      <div className="shell">
        {error ? <p className="error">{error}</p> : null}
        {menu ? (
          <>
            <div className="actions">
              <Link className="btn btn-big" to={`/m/${menu.slug}/pedir`}>Pedir ahora</Link>
              {menu.maps_url ? <a className="btn btn-quiet" href={menu.maps_url} target="_blank" rel="noreferrer">Cómo llegar</a> : null}
            </div>
            <p className="pay-note">
              {menu.is_demo
                ? `Demo: pagas ${formatMxn(menu.demo_charge_centavos ?? 100)} reales con CoDi desde la app de tu banco.`
                : menu.accepts_codi
                  ? "Pagas con CoDi desde la app de tu banco."
                  : "Pides aquí y pagas en caja."}
            </p>
            {menu.hours.length ? (
              <details className="hours">
                <summary>Horario</summary>
                {weekdays.map((day, weekday) => {
                  const slots = menu.hours.filter((hour) => hour.weekday === weekday)
                  return (
                    <p key={day}>
                      <span>{day}</span> {slots.length ? slots.map((slot) => `${slot.opens}–${slot.closes}`).join(", ") : "cerrado"}
                    </p>
                  )
                })}
              </details>
            ) : null}
            {menu.categories.length === 0 ? <p className="empty">Este negocio todavía está preparando su carta.</p> : null}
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
            <p className="legal">
              <Link to="/privacidad">Aviso de privacidad</Link> · Carta hecha con <Link to="/">TuWebMX Menús</Link>
            </p>
          </>
        ) : null}
      </div>
    </main>
  )
}

export default function App() {
  return (
    <Routes>
      <Route path="/" element={<Home />} />
      <Route path="/entrar" element={<Acceso intent="entrar" />} />
      <Route path="/empezar" element={<Acceso intent="empezar" />} />
      <Route path="/crear-cuenta" element={<Navigate to="/empezar" replace />} />
      <Route path="/empezar/:paso" element={<Onboarding />} />
      <Route path="/panel" element={<Dashboard />} />
      <Route path="/panel/carta" element={<CartaPage />} />
      <Route path="/panel/importar" element={<Navigate to="/panel/carta" replace />} />
      <Route path="/panel/negocio" element={<NegocioPage />} />
      <Route path="/panel/cobros" element={<Cobros />} />
      <Route path="/panel/caja" element={<Caja />} />
      <Route path="/panel/cocina" element={<Kitchen />} />
      <Route path="/m/:slug" element={<PublicMenu />} />
      <Route path="/m/:slug/pedir" element={<CartFlow />} />
      <Route path="/privacidad" element={<Privacidad />} />
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  )
}
