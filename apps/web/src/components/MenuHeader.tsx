import { Link } from "react-router-dom"
import { formatMxn } from "../api"

export type MenuSummary = {
  name: string
  slug: string
  address?: string | null
  is_open?: boolean
  is_manually_closed?: boolean
  is_demo?: boolean
  demo_charge_centavos?: number | null
}

/** Cabecera del negocio en la carta, el pedido y el ticket: el cliente nunca pierde dónde está. */
export function MenuHeader({ menu, back }: { menu: MenuSummary; back?: { to: string; label: string } }) {
  const statusText = menu.is_manually_closed ? "Cerrado por hoy" : menu.is_open ? "Abierto ahora" : "Cerrado ahora"
  return (
    <>
      {menu.is_demo ? (
        <p className="demo-ribbon">
          <strong>Demo</strong> · Cada pedido se cobra con un CoDi real de {formatMxn(menu.demo_charge_centavos ?? 100)}, sin importar el total.
        </p>
      ) : null}
      <header className="shop-head">
        <div className="shop-head-inner">
          {back ? <Link className="shop-back" to={back.to}>← {back.label}</Link> : null}
          {menu.is_open !== undefined ? <p className={menu.is_open ? "status status-open" : "status"}>{statusText}</p> : null}
          <p className="shop-name">{menu.name}</p>
          {menu.address ? <p className="shop-place">{menu.address}</p> : null}
        </div>
      </header>
    </>
  )
}
