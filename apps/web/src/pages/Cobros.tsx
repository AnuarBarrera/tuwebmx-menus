import { useCallback, useEffect, useState, type FormEvent } from "react"
import { api, type PayoutAccount } from "../api"
import { PanelLayout, useMembership } from "./Panel"

// Los tres primeros dígitos de la CLABE identifican al banco.
const banks: Record<string, string> = {
  "002": "Banamex",
  "012": "BBVA",
  "014": "Santander",
  "021": "HSBC",
  "030": "BanBajío",
  "036": "Inbursa",
  "044": "Scotiabank",
  "058": "Banregio",
  "072": "Banorte",
  "127": "Banco Azteca",
  "137": "BanCoppel",
  "638": "Nu",
  "646": "STP",
  "722": "Mercado Pago",
}

function clabeOk(clabe: string): boolean {
  if (!/^\d{18}$/.test(clabe)) return false
  const weights = [3, 7, 1]
  const total = clabe
    .slice(0, 17)
    .split("")
    .reduce((sum, digit, index) => sum + ((Number(digit) * weights[index % 3]) % 10), 0)
  return (10 - (total % 10)) % 10 === Number(clabe[17])
}

const statusText: Record<PayoutAccount["codi_status"], { title: string; detail: string }> = {
  stored: { title: "Guardada", detail: "Aún no se registra en CoDi." },
  pending: { title: "Enviada a Banxico", detail: "Pey ya la recibió. La activación tarda hasta 5 días hábiles." },
  processing: { title: "En revisión", detail: "Banxico está activando tu cuenta para CoDi." },
  active: { title: "Activa", detail: "Ya cobras con CoDi. El dinero llega directo a esta cuenta." },
  error: { title: "Rechazada", detail: "Banxico no pudo activarla. Revisa los datos y guárdala otra vez." },
}

export function Cobros() {
  const membership = useMembership()
  const [account, setAccount] = useState<PayoutAccount | null>(null)
  const [isDemo, setIsDemo] = useState(false)
  const [editing, setEditing] = useState(false)
  const [entity, setEntity] = useState<"PERSON" | "BUSINESS">("PERSON")
  const [legalName, setLegalName] = useState("")
  const [clabe, setClabe] = useState("")
  const [taxId, setTaxId] = useState("")
  const [error, setError] = useState("")
  const [busy, setBusy] = useState(false)

  const load = useCallback(async () => {
    if (!membership) return
    const body = await api<{ account: PayoutAccount | null; is_demo: boolean }>(
      `/api/v1/businesses/${membership.business_id}/payout-account`,
    )
    setAccount(body.account)
    setIsDemo(body.is_demo)
    setEditing(body.account === null)
  }, [membership])

  useEffect(() => {
    void load()
  }, [load])

  // Mientras Banxico revisa, el estado se vuelve a consultar cada minuto.
  useEffect(() => {
    if (!account || !["pending", "processing"].includes(account.codi_status)) return
    const timer = window.setInterval(() => void load(), 60000)
    return () => window.clearInterval(timer)
  }, [account, load])

  const bank = banks[clabe.slice(0, 3)]
  const complete = clabe.length === 18
  const valid = clabeOk(clabe)

  async function save(event: FormEvent) {
    event.preventDefault()
    if (!membership) return
    setError("")
    setBusy(true)
    try {
      const body = await api<{ account: PayoutAccount }>(`/api/v1/businesses/${membership.business_id}/payout-account`, {
        method: "PUT",
        body: JSON.stringify({
          alias: bank ? `${bank} ${clabe.slice(-4)}` : `Cuenta ${clabe.slice(-4)}`,
          legal_name: legalName.trim(),
          clabe,
          entity,
          tax_id: taxId.trim() || undefined,
        }),
      })
      setAccount(body.account)
      setEditing(false)
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "No se pudo guardar la CLABE")
    } finally {
      setBusy(false)
    }
  }

  const order = ["stored", "pending", "processing", "active"]

  return (
    <PanelLayout membership={membership}>
      <h1>Cobros con CoDi</h1>
      <p className="lede">Tus clientes pagan desde la app de su banco y el dinero llega a tu cuenta. Sin terminal y sin efectivo.</p>
      {isDemo ? (
        <p className="notice">
          Estás en la demo: aquí puedes probar el formulario, pero no damos de alta cuentas reales. Los cobros de $1 de la demo sí son
          reales y llegan a la cuenta del equipo.
        </p>
      ) : null}

      {account && !editing ? (
        <section className="account">
          <p className="account-line">
            <strong>{account.alias}</strong> · CLABE terminación {account.clabe_last4}
          </p>
          <p className="account-holder">{account.legal_name}</p>
          <ol className="account-steps">
            {order.map((step) => {
              const reached = account.codi_status !== "error" && order.indexOf(account.codi_status) >= order.indexOf(step)
              return (
                <li key={step} className={reached ? "reached" : ""} aria-current={account.codi_status === step ? "step" : undefined}>
                  {statusText[step as PayoutAccount["codi_status"]].title}
                </li>
              )
            })}
          </ol>
          <p className={account.codi_status === "error" ? "error" : "pay-state"}>
            {statusText[account.codi_status].detail}
            {account.error ? ` (${account.error})` : ""}
          </p>
          <button type="button" className="quiet" onClick={() => setEditing(true)}>Cambiar cuenta</button>
        </section>
      ) : null}

      {editing ? (
        <form className="clabe-form" onSubmit={save}>
          <div className="choices compact" role="radiogroup" aria-label="Titular de la cuenta">
            <button type="button" role="radio" aria-checked={entity === "PERSON"} className="choice" onClick={() => setEntity("PERSON")}>
              <strong>Persona física</strong>
              <span>La cuenta está a tu nombre</span>
            </button>
            <button type="button" role="radio" aria-checked={entity === "BUSINESS"} className="choice" onClick={() => setEntity("BUSINESS")}>
              <strong>Empresa</strong>
              <span>A nombre de una razón social</span>
            </button>
          </div>
          <label>
            CLABE interbancaria
            <input
              className="clabe-input"
              inputMode="numeric"
              autoComplete="off"
              placeholder="18 dígitos"
              value={clabe.replace(/(\d{3})(\d{3})(\d{0,11})(\d?)/, (_, a, b, c, d) => [a, b, c, d].filter(Boolean).join(" "))}
              onChange={(event) => setClabe(event.target.value.replace(/\D/g, "").slice(0, 18))}
              required
            />
          </label>
          <p className={complete && !valid ? "error" : "hint"}>
            {complete ? (valid ? `✓ CLABE válida${bank ? ` de ${bank}` : ""}` : "El último dígito no coincide: revisa la CLABE.") : bank ? `Banco: ${bank}` : "La encuentras en tu app del banco."}
          </p>
          <label>
            {entity === "PERSON" ? "Nombre completo del titular" : "Razón social"}
            <input value={legalName} onChange={(event) => setLegalName(event.target.value)} autoComplete="name" required />
          </label>
          <label>
            RFC (opcional)
            <input value={taxId} onChange={(event) => setTaxId(event.target.value.toUpperCase())} maxLength={13} />
          </label>
          {error ? <p className="error">{error}</p> : null}
          <div className="actions">
            <button type="submit" disabled={busy || !valid || !legalName.trim()}>{busy ? "Registrando en CoDi…" : "Registrar mi cuenta"}</button>
            {account ? <button type="button" className="quiet" onClick={() => setEditing(false)}>Cancelar</button> : null}
          </div>
        </form>
      ) : null}
    </PanelLayout>
  )
}
