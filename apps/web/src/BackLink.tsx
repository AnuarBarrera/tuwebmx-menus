import { Link, useNavigate } from "react-router-dom"

type Props = { to?: string; children: string }

/**
 * Con `to`, enlaza a esa ruta. Sin `to`, vuelve atrás en el historial de la app y solo aparece
 * si hay a dónde volver (quien llega directo, por ejemplo desde un QR, no lo ve).
 */
export function BackLink({ to, children }: Props) {
  const navigate = useNavigate()
  if (to) {
    return <Link className="back" to={to}>← {children}</Link>
  }
  const canGoBack = ((window.history.state as { idx?: number } | null)?.idx ?? 0) > 0
  if (!canGoBack) return null
  return (
    <button type="button" className="back" onClick={() => navigate(-1)}>
      ← {children}
    </button>
  )
}
