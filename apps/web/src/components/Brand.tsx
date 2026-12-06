import { useEffect, useState } from "react"
import { Link, useNavigate } from "react-router-dom"
import { api } from "../api"

export function Brand() {
  return (
    <Link className="brand" to="/">
      <span className="brand-tile" aria-hidden="true" />
      TuWebMX Menús
    </Link>
  )
}

export function useDemoEnabled(): boolean {
  const [enabled, setEnabled] = useState(false)
  useEffect(() => {
    api<{ enabled: boolean }>("/api/v1/auth/demo")
      .then((status) => setEnabled(status.enabled))
      .catch(() => setEnabled(false))
  }, [])
  return enabled
}

export function DemoButton({ className = "btn btn-quiet", label = "Probar la demo" }: { className?: string; label?: string }) {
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
        {busy ? "Preparando la demo…" : label}
      </button>
      {error ? <p className="error">{error}</p> : null}
    </>
  )
}

export function DemoAlt() {
  if (!useDemoEnabled()) return null
  return (
    <div className="demo-alt">
      <p>¿Solo quieres verlo funcionar? Entra a una fonda de prueba con carta y pedidos listos.</p>
      <DemoButton />
    </div>
  )
}
