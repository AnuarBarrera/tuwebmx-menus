import { useEffect, useState, type FormEvent } from "react"
import { Link, Navigate, useNavigate, useParams } from "react-router-dom"
import { api, browserTimezone, loadSession, type Membership } from "../api"
import { AddressPicker, type PickedPlace } from "../components/AddressPicker"
import { Brand } from "../components/Brand"
import { HourPresets, presetHours, type Preset } from "../components/HourPresets"
import { MenuImporter } from "../components/MenuImporter"
import { ShareMenu } from "../components/ShareMenu"

const steps = ["negocio", "ubicacion", "horario", "carta", "listo"] as const
type Step = (typeof steps)[number]

function Progress({ step }: { step: Step }) {
  const index = steps.indexOf(step)
  return (
    <ol className="tiles-progress" aria-label={`Paso ${index + 1} de ${steps.length}`}>
      {steps.map((name, i) => (
        <li key={name} className={i < index || step === "listo" ? "done" : i === index ? "current" : ""} aria-current={i === index ? "step" : undefined} />
      ))}
    </ol>
  )
}

export function Onboarding() {
  const { paso = "negocio" } = useParams()
  const navigate = useNavigate()
  const step = (steps as readonly string[]).includes(paso) ? (paso as Step) : "negocio"
  const [membership, setMembership] = useState<Membership | null | undefined>(undefined)
  const [name, setName] = useState("")
  const [place, setPlace] = useState<PickedPlace | null>(null)
  const [preset, setPreset] = useState<string | null>(null)
  const [published, setPublished] = useState(0)
  const [error, setError] = useState("")
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    loadSession()
      .then((session) => setMembership(session.membership))
      .catch(() => navigate("/entrar"))
  }, [navigate])

  function go(next: Step) {
    setError("")
    navigate(`/empezar/${next}`)
  }

  async function createBusiness(event: FormEvent) {
    event.preventDefault()
    setError("")
    setBusy(true)
    try {
      await api("/api/v1/businesses", {
        method: "POST",
        body: JSON.stringify({ name: name.trim(), timezone: browserTimezone() }),
      })
      setMembership((await loadSession()).membership)
      go("ubicacion")
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "No pudimos crear tu negocio")
    } finally {
      setBusy(false)
    }
  }

  async function savePlace(picked: PickedPlace) {
    setPlace(picked)
    if (!membership) return
    try {
      await api(`/api/v1/businesses/${membership.business_id}`, { method: "PATCH", body: JSON.stringify(picked) })
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "No pudimos guardar la dirección")
    }
  }

  async function saveHours(chosen: Preset) {
    if (!membership) return
    setPreset(chosen.id)
    setBusy(true)
    setError("")
    try {
      await api(`/api/v1/businesses/${membership.business_id}/hours`, {
        method: "PUT",
        body: JSON.stringify({ intervals: presetHours(chosen) }),
      })
      go("carta")
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "No pudimos guardar el horario")
    } finally {
      setBusy(false)
    }
  }

  if (membership === undefined) return <main className="shell narrow"><p>Cargando…</p></main>
  if (step !== "negocio" && !membership) return <Navigate to="/empezar/negocio" replace />
  if (step === "negocio" && membership) return <Navigate to="/empezar/ubicacion" replace />

  return (
    <main className="shell narrow onboarding">
      <div className="onboarding-top">
        <Brand />
        {membership && step !== "listo" ? <Link className="skip" to="/panel">Terminar después</Link> : null}
      </div>
      <Progress step={step} />
      {error ? <p className="error">{error}</p> : null}

      {step === "negocio" ? (
        <form onSubmit={createBusiness} className="step">
          <h1>¿Cómo se llama tu negocio?</h1>
          <p className="lede">Así lo verán tus clientes en la carta y en su app del banco al pagar.</p>
          <label>
            Nombre del negocio
            <input value={name} onChange={(event) => setName(event.target.value)} placeholder="Taquería La Esquina" maxLength={120} required autoFocus />
          </label>
          <button type="submit" disabled={busy || !name.trim()}>{busy ? "Creando…" : "Continuar"}</button>
        </form>
      ) : null}

      {step === "ubicacion" ? (
        <div className="step">
          <h1>¿Dónde te encuentran?</h1>
          <p className="lede">Con un toque usamos tu ubicación. Tus clientes verán un botón de «Cómo llegar».</p>
          <AddressPicker value={place?.address ?? ""} onPick={(picked) => void savePlace(picked)} />
          <div className="actions">
            <button type="button" disabled={!place} onClick={() => go("horario")}>Continuar</button>
            <button type="button" className="quiet" onClick={() => go("horario")}>Es solo para llevar, omitir</button>
          </div>
        </div>
      ) : null}

      {step === "horario" ? (
        <div className="step">
          <h1>¿Cuándo abres?</h1>
          <p className="lede">Elige el más parecido; lo ajustas cuando quieras. Fuera de horario la carta avisa que estás cerrado.</p>
          <HourPresets selected={preset} onChoose={(chosen) => void saveHours(chosen)} busy={busy} />
        </div>
      ) : null}

      {step === "carta" && membership ? (
        <div className="step">
          <h1>Ahora tu carta</h1>
          <p className="lede">Tómale foto a la carta que ya tienes. La leemos y tú solo confirmas los precios.</p>
          <MenuImporter
            businessId={membership.business_id}
            onPublished={(count) => {
              setPublished(count)
              go("listo")
            }}
          />
          <button type="button" className="quiet" onClick={() => go("listo")}>No la tengo a la mano, después</button>
        </div>
      ) : null}

      {step === "listo" && membership ? (
        <div className="step">
          <h1>¡Ya estás en línea!</h1>
          <p className="lede">
            {published > 0 ? `Tu carta con ${published} platillos ya se puede ver y pedir.` : "Tu negocio ya tiene su página."} Comparte
            el enlace o imprime el QR para tus mesas.
          </p>
          <ShareMenu slug={membership.slug} name={membership.name} />
          <div className="next-up">
            <h2>Último paso para cobrar con CoDi</h2>
            <p>Agrega la CLABE donde quieres recibir el dinero. Banxico la activa en hasta 5 días hábiles.</p>
            <div className="actions">
              <Link className="btn" to="/panel/cobros">Agregar mi CLABE</Link>
              <Link className="btn btn-quiet" to="/panel">Ir a mi panel</Link>
            </div>
          </div>
        </div>
      ) : null}
    </main>
  )
}
