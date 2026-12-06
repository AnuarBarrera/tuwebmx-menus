import { useEffect, useRef, useState, type ClipboardEvent, type FormEvent, type KeyboardEvent } from "react"
import { Link, useNavigate } from "react-router-dom"
import { api, loadSession } from "../api"
import { Brand, DemoAlt } from "../components/Brand"

const LENGTH = 8

function CodeBoxes({ value, onChange, disabled }: { value: string; onChange: (code: string) => void; disabled: boolean }) {
  const refs = useRef<(HTMLInputElement | null)[]>([])

  useEffect(() => {
    refs.current[0]?.focus()
  }, [])

  function setAt(index: number, digits: string) {
    const chars = value.padEnd(LENGTH, " ").split("")
    let cursor = index
    for (const digit of digits) {
      if (cursor >= LENGTH) break
      chars[cursor] = digit
      cursor += 1
    }
    onChange(chars.join("").replace(/\s+$/, ""))
    refs.current[Math.min(cursor, LENGTH - 1)]?.focus()
  }

  function onKey(index: number, event: KeyboardEvent<HTMLInputElement>) {
    if (event.key === "Backspace" && !value[index] && index > 0) {
      const chars = value.split("")
      chars[index - 1] = " "
      onChange(chars.join("").replace(/\s+$/, ""))
      refs.current[index - 1]?.focus()
      event.preventDefault()
    }
    if (event.key === "ArrowLeft" && index > 0) refs.current[index - 1]?.focus()
    if (event.key === "ArrowRight" && index < LENGTH - 1) refs.current[index + 1]?.focus()
  }

  function onPaste(event: ClipboardEvent<HTMLInputElement>) {
    const digits = event.clipboardData.getData("text").replace(/\D/g, "").slice(0, LENGTH)
    if (!digits) return
    event.preventDefault()
    setAt(0, digits)
  }

  return (
    <div className="code-boxes" role="group" aria-label="Código de 8 dígitos">
      {Array.from({ length: LENGTH }, (_, index) => (
        <input
          key={index}
          ref={(element) => {
            refs.current[index] = element
          }}
          className={index === 3 ? "code-box code-gap" : "code-box"}
          inputMode="numeric"
          autoComplete={index === 0 ? "one-time-code" : "off"}
          aria-label={`Dígito ${index + 1}`}
          maxLength={LENGTH}
          disabled={disabled}
          value={value[index]?.trim() ?? ""}
          onKeyDown={(event) => onKey(index, event)}
          onPaste={onPaste}
          onChange={(event) => {
            const digits = event.target.value.replace(/\D/g, "")
            if (digits) setAt(index, digits.length > 1 && index === 0 ? digits : digits.slice(-1))
          }}
        />
      ))}
    </div>
  )
}

export function Acceso({ intent }: { intent: "entrar" | "empezar" }) {
  const navigate = useNavigate()
  const [email, setEmail] = useState("")
  const [sentTo, setSentTo] = useState("")
  const [code, setCode] = useState("")
  const [error, setError] = useState("")
  const [busy, setBusy] = useState(false)
  const [cooldown, setCooldown] = useState(0)

  // Con sesión abierta no hace falta otro código.
  useEffect(() => {
    loadSession()
      .then((session) => navigate(session.membership ? "/panel" : "/empezar/negocio", { replace: true }))
      .catch(() => undefined)
  }, [navigate])

  useEffect(() => {
    if (cooldown <= 0) return
    const timer = window.setTimeout(() => setCooldown(cooldown - 1), 1000)
    return () => window.clearTimeout(timer)
  }, [cooldown])

  async function sendCode(event?: FormEvent) {
    event?.preventDefault()
    setError("")
    setBusy(true)
    try {
      await api("/api/v1/auth/code", { method: "POST", body: JSON.stringify({ email }) })
      setSentTo(email.trim().toLowerCase())
      setCode("")
      setCooldown(30)
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "No pudimos enviar el código")
    } finally {
      setBusy(false)
    }
  }

  async function verify(full: string) {
    setError("")
    setBusy(true)
    try {
      await api("/api/v1/auth/code/verify", {
        method: "POST",
        body: JSON.stringify({ email: sentTo, code: full }),
      })
      const session = await loadSession()
      navigate(session.membership ? "/panel" : "/empezar/negocio")
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "No pudimos validar el código")
      setCode("")
      setBusy(false)
    }
  }

  function onCode(next: string) {
    setCode(next)
    if (/^\d{8}$/.test(next)) void verify(next)
  }

  return (
    <main className="shell narrow">
      <Brand />
      {!sentTo ? (
        <>
          <h1>{intent === "empezar" ? "Pon tu carta en línea hoy" : "Entra a tu panel"}</h1>
          <p className="lede">
            Escribe tu correo y te mandamos un código de 8 dígitos. Sin contraseñas que recordar.
          </p>
          <form onSubmit={sendCode} className="auth-form">
            <label>
              Tu correo
              <input
                type="email"
                autoComplete="email"
                inputMode="email"
                placeholder="tu@correo.com"
                value={email}
                onChange={(event) => setEmail(event.target.value)}
                required
                autoFocus
              />
            </label>
            {error ? <p className="error">{error}</p> : null}
            <button type="submit" disabled={busy}>{busy ? "Enviando…" : "Recibir mi código"}</button>
          </form>
        </>
      ) : (
        <>
          <h1>Revisa tu correo</h1>
          <p className="lede">
            Enviamos un código a <strong>{sentTo}</strong>. Pégalo o escríbelo aquí; entra solo al completarlo.
          </p>
          <div className="auth-form">
            <CodeBoxes value={code} onChange={onCode} disabled={busy} />
            {busy ? <p className="hint">Validando…</p> : null}
            {error ? <p className="error">{error}</p> : null}
            <div className="actions">
              <button type="button" className="quiet" disabled={busy || cooldown > 0} onClick={() => void sendCode()}>
                {cooldown > 0 ? `Reenviar en ${cooldown} s` : "Reenviar código"}
              </button>
              <button type="button" className="quiet" disabled={busy} onClick={() => { setSentTo(""); setError("") }}>
                Usar otro correo
              </button>
            </div>
            <p className="hint">¿No llega? Revisa spam o promociones. El código vence en 10 minutos.</p>
          </div>
        </>
      )}
      <DemoAlt />
      <p className="legal">
        Al continuar aceptas el <Link to="/privacidad">aviso de privacidad</Link>.
      </p>
    </main>
  )
}
