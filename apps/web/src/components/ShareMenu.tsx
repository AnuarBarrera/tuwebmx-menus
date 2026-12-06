import QRCode from "qrcode"
import { useEffect, useState } from "react"
import { Link } from "react-router-dom"
import { menuUrl } from "../api"

export function ShareMenu({ slug, name }: { slug: string; name: string }) {
  const url = menuUrl(slug)
  const [qr, setQr] = useState("")
  const [copied, setCopied] = useState(false)

  useEffect(() => {
    QRCode.toDataURL(url, { margin: 1, width: 480, color: { dark: "#0f1d44", light: "#ffffff" } })
      .then(setQr)
      .catch(() => setQr(""))
  }, [url])

  async function copy() {
    try {
      await navigator.clipboard.writeText(url)
      setCopied(true)
      window.setTimeout(() => setCopied(false), 2000)
    } catch {
      setCopied(false)
    }
  }

  function printQr() {
    const page = window.open("", "_blank", "width=600,height=800")
    if (!page) return
    page.document.title = `QR de ${name}`
    const body = page.document.body
    body.style.cssText = "font-family:Arial,sans-serif;text-align:center;padding:40px;color:#0f1d44"
    const title = page.document.createElement("h1")
    title.textContent = name
    const hint = page.document.createElement("p")
    hint.textContent = "Escanea para ver la carta, pedir y pagar con CoDi"
    hint.style.fontSize = "20px"
    const image = page.document.createElement("img")
    image.src = qr
    image.style.cssText = "width:320px;height:320px;margin:24px auto;display:block"
    const link = page.document.createElement("p")
    link.textContent = url
    body.append(title, hint, image, link)
    image.onload = () => page.print()
  }

  const whatsapp = `https://wa.me/?text=${encodeURIComponent(`Mira la carta de ${name} y pide desde aquí: ${url}`)}`

  return (
    <div className="share">
      {qr ? <img className="share-qr" src={qr} alt={`Código QR de la carta de ${name}`} /> : <div className="share-qr" />}
      <div className="share-body">
        <p className="share-url">{url.replace(/^https?:\/\//, "")}</p>
        <div className="share-actions">
          <button type="button" onClick={() => void copy()}>{copied ? "¡Copiado!" : "Copiar enlace"}</button>
          <a className="btn btn-quiet" href={whatsapp} target="_blank" rel="noreferrer">Enviar por WhatsApp</a>
          <button type="button" className="quiet" disabled={!qr} onClick={printQr}>Imprimir QR</button>
          <Link className="btn btn-quiet" to={`/m/${slug}`}>Ver mi carta</Link>
        </div>
      </div>
    </div>
  )
}
