import { useEffect, useRef, useState } from "react"

// Photon (OpenStreetMap) admite búsqueda mientras se escribe y no pide clave. Se limita a México.
const PHOTON = "https://photon.komoot.io"
const MEXICO_BBOX = "-118.6,14.3,-86.5,32.8"

export type PickedPlace = { address: string; maps_url: string }

type Feature = {
  geometry: { coordinates: [number, number] }
  properties: Record<string, string | undefined>
}

function label(feature: Feature): string {
  const p = feature.properties
  const street = [p.street, p.housenumber].filter(Boolean).join(" ")
  const first = p.name && p.name !== p.street ? p.name : ""
  const parts = [first, street, p.district ?? p.locality, p.postcode ? `C.P. ${p.postcode}` : "", p.city, p.state]
  return parts.filter((part, index) => part && parts.indexOf(part) === index).join(", ")
}

function mapsUrl(feature: Feature): string {
  const [lon, lat] = feature.geometry.coordinates
  return `https://www.google.com/maps/search/?api=1&query=${lat.toFixed(6)},${lon.toFixed(6)}`
}

async function photon(path: string): Promise<Feature[]> {
  const response = await fetch(`${PHOTON}${path}`)
  if (!response.ok) throw new Error("búsqueda no disponible")
  const body = (await response.json()) as { features?: Feature[] }
  return (body.features ?? []).filter((feature) => feature.properties.countrycode === "MX" || !feature.properties.countrycode)
}

export function AddressPicker({ value, onPick }: { value: string; onPick: (place: PickedPlace) => void }) {
  const [query, setQuery] = useState(value)
  const [results, setResults] = useState<Feature[]>([])
  const [open, setOpen] = useState(false)
  const [status, setStatus] = useState("")
  const [active, setActive] = useState(-1)
  // Texto ya elegido o guardado: mostrarlo no debe lanzar una búsqueda.
  const settled = useRef(value)

  useEffect(() => {
    settled.current = value
    setQuery(value)
  }, [value])

  useEffect(() => {
    if (query === settled.current) return
    const text = query.trim()
    if (text.length < 4) {
      setResults([])
      return
    }
    const controller = new AbortController()
    const timer = window.setTimeout(() => {
      fetch(`${PHOTON}/api/?q=${encodeURIComponent(text)}&limit=6&bbox=${MEXICO_BBOX}`, { signal: controller.signal })
        .then((response) => response.json() as Promise<{ features?: Feature[] }>)
        .then((body) => {
          setResults((body.features ?? []).filter((feature) => label(feature)).slice(0, 5))
          setOpen(true)
          setActive(-1)
        })
        .catch(() => undefined)
    }, 300)
    return () => {
      controller.abort()
      window.clearTimeout(timer)
    }
  }, [query])

  function choose(feature: Feature) {
    const address = label(feature)
    settled.current = address
    setQuery(address)
    setOpen(false)
    setResults([])
    setStatus("")
    onPick({ address, maps_url: mapsUrl(feature) })
  }

  // OpenStreetMap tiene pocos números exteriores en México: lo escrito siempre se puede usar tal cual.
  function chooseTyped() {
    const address = query.trim()
    settled.current = address
    setOpen(false)
    setResults([])
    onPick({ address, maps_url: `https://www.google.com/maps/search/?api=1&query=${encodeURIComponent(address)}` })
  }

  const typedOption = query.trim().length >= 6

  function locate() {
    if (!navigator.geolocation) {
      setStatus("Tu navegador no comparte ubicación. Busca tu dirección arriba.")
      return
    }
    setStatus("Buscando dónde estás…")
    navigator.geolocation.getCurrentPosition(
      (position) => {
        const { latitude, longitude } = position.coords
        photon(`/reverse?lat=${latitude}&lon=${longitude}&limit=1`)
          .then(([feature]) => {
            if (!feature) throw new Error("sin resultado")
            // Se guarda el punto exacto del celular, no el de la calle encontrada.
            feature.geometry.coordinates = [longitude, latitude]
            choose(feature)
          })
          .catch(() => setStatus("No encontramos la calle. Escribe tu dirección arriba."))
      },
      () => setStatus("No diste permiso de ubicación. Escribe tu dirección arriba."),
      { enableHighAccuracy: true, timeout: 10000 },
    )
  }

  return (
    <div className="address-picker">
      <label>
        Dirección
        <input
          role="combobox"
          aria-expanded={open && (results.length > 0 || typedOption)}
          aria-controls="address-options"
          aria-autocomplete="list"
          autoComplete="off"
          placeholder="Calle, número y colonia"
          value={query}
          onChange={(event) => {
            setQuery(event.target.value)
            setOpen(true)
          }}
          onFocus={() => results.length && setOpen(true)}
          onKeyDown={(event) => {
            if (!open || results.length === 0) return
            if (event.key === "ArrowDown") {
              event.preventDefault()
              setActive((active + 1) % results.length)
            } else if (event.key === "ArrowUp") {
              event.preventDefault()
              setActive((active - 1 + results.length) % results.length)
            } else if (event.key === "Enter" && active >= 0) {
              event.preventDefault()
              choose(results[active])
            } else if (event.key === "Escape") {
              setOpen(false)
            }
          }}
        />
      </label>
      {open && (results.length > 0 || typedOption) ? (
        <ul className="address-options" id="address-options" role="listbox">
          {typedOption ? (
            <li role="option" aria-selected={false}>
              <button type="button" className="typed" onClick={chooseTyped}>
                Usar «{query.trim()}» tal como lo escribí
              </button>
            </li>
          ) : null}
          {results.map((feature, index) => (
            <li key={`${label(feature)}-${index}`} role="option" aria-selected={index === active}>
              <button type="button" onClick={() => choose(feature)}>{label(feature)}</button>
            </li>
          ))}
        </ul>
      ) : null}
      <button type="button" className="quiet locate" onClick={locate}>
        Usar mi ubicación actual
      </button>
      {status ? <p className="hint">{status}</p> : null}
      <p className="hint source">Direcciones de © OpenStreetMap</p>
    </div>
  )
}
