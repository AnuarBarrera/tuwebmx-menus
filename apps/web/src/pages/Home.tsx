import { Link } from "react-router-dom"
import { DemoButton, useDemoEnabled } from "../components/Brand"

function PhoneTicket() {
  return (
    <div className="phone" aria-hidden="true">
      <div className="phone-screen">
        <p className="phone-shop">Taquería La Esquina</p>
        <div className="phone-lines">
          <p><span>2 × Pastor</span><span>$36.00</span></p>
          <p><span>1 × Horchata</span><span>$25.00</span></p>
        </div>
        <div className="ticket phone-ticket">
          <p className="ticket-caption">Tu pedido</p>
          <p className="ticket-number">27</p>
          <p className="ticket-status paid">Pagado con CoDi</p>
          <p className="ticket-total">Total <span className="price">$61.00</span></p>
        </div>
      </div>
    </div>
  )
}

export function Home() {
  const demo = useDemoEnabled()
  return (
    <>
      <div className="home-strip" aria-hidden="true" />
      <main className="home">
        <section className="hero shell wide">
          <div className="hero-copy">
            <p className="brand brand-static"><span className="brand-tile" aria-hidden="true" />TuWebMX Menús</p>
            <h1>Que tus clientes pidan y te paguen desde su celular.</h1>
            <p className="lede">
              Le tomas foto a tu carta y en un minuto está en línea. Tus clientes escanean el QR, piden y pagan con CoDi desde la app de su
              banco. El dinero llega directo a tu cuenta.
            </p>
            <div className="actions">
              <Link className="btn btn-big" to="/empezar">Poner mi carta en línea</Link>
              {demo ? <DemoButton className="btn btn-quiet btn-big" label="Ver la demo" /> : null}
            </div>
            <p className="hero-note">Sin terminal, sin contraseñas y sin que tus clientes descarguen nada. <Link to="/entrar">¿Ya tienes cuenta? Entra</Link></p>
          </div>
          <PhoneTicket />
        </section>

        <section className="shell wide band">
          <h2>Así de fácil</h2>
          <ol className="steps">
            <li>
              <strong>Toma foto de tu carta</strong>
              <span>Leemos platillos y precios por ti. Solo confirmas y publicas.</span>
            </li>
            <li>
              <strong>Pon el QR en tus mesas</strong>
              <span>Lo imprimes desde tu panel o mandas el enlace por WhatsApp.</span>
            </li>
            <li>
              <strong>Cobra con CoDi</strong>
              <span>Tu cliente autoriza en su banco y tú ves el pedido pagado en caja y en cocina.</span>
            </li>
          </ol>
        </section>

        <section className="shell wide why">
          <div>
            <h3>Menos efectivo en caja</h3>
            <p>Sin cambio que buscar ni billetes que contar al cierre. Cada pago queda registrado.</p>
          </div>
          <div>
            <h3>Cada pedido con número</h3>
            <p>El cliente recibe su número al pagar. Cocina lo ve al instante y avisa cuando está listo.</p>
          </div>
          <div>
            <h3>Tu carta siempre al día</h3>
            <p>Marca un platillo agotado con un toque y deja de recibir pedidos que no puedes cumplir.</p>
          </div>
        </section>

        <section className="shell wide closing">
          <h2>Tu carta puede estar en línea antes de que termines tu café.</h2>
          <div className="actions">
            <Link className="btn btn-big btn-mango" to="/empezar">Empezar ahora</Link>
          </div>
          <p className="legal"><Link to="/privacidad">Aviso de privacidad</Link></p>
        </section>
      </main>
    </>
  )
}
