import { useRef, useState } from "react"
import { api, pesosToCentavos } from "../api"

type DraftProduct = { name: string; description: string | null; price_minor: number | null }
type DraftCategory = { name: string; products: DraftProduct[] }
type ImportResult = { id: string; result_json: { categories: DraftCategory[] } }

type Row = { key: string; name: string; description: string | null; price: string; keep: boolean }
type Group = { name: string; rows: Row[] }

function toGroups(categories: DraftCategory[]): Group[] {
  return categories
    .filter((category) => category.products.length > 0)
    .map((category, ci) => ({
      name: category.name,
      rows: category.products.map((product, pi) => ({
        key: `${ci}-${pi}`,
        name: product.name,
        description: product.description,
        price: product.price_minor === null ? "" : (product.price_minor / 100).toFixed(product.price_minor % 100 ? 2 : 0),
        keep: true,
      })),
    }))
}

/** Foto de la carta → borrador revisable → carta publicada. */
export function MenuImporter({ businessId, onPublished, compact = false }: { businessId: string; onPublished: (count: number) => void; compact?: boolean }) {
  const input = useRef<HTMLInputElement>(null)
  const [importId, setImportId] = useState<string | null>(null)
  const [groups, setGroups] = useState<Group[]>([])
  const [preview, setPreview] = useState<string[]>([])
  const [busy, setBusy] = useState<"" | "reading" | "publishing">("")
  const [error, setError] = useState("")

  async function read(files: FileList | null) {
    if (!files || files.length === 0) return
    setError("")
    setBusy("reading")
    setGroups([])
    setPreview(Array.from(files).slice(0, 5).map((file) => URL.createObjectURL(file)))
    const form = new FormData()
    for (const file of Array.from(files).slice(0, 5)) form.append("images", file)
    try {
      const result = await api<ImportResult>(`/api/v1/businesses/${businessId}/imports`, { method: "POST", body: form })
      setImportId(result.id)
      setGroups(toGroups(result.result_json.categories))
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "No pudimos leer la foto")
    } finally {
      setBusy("")
      if (input.current) input.current.value = ""
    }
  }

  function update(groupIndex: number, key: string, patch: Partial<Row>) {
    setGroups((current) =>
      current.map((group, gi) =>
        gi === groupIndex ? { ...group, rows: group.rows.map((row) => (row.key === key ? { ...row, ...patch } : row)) } : group,
      ),
    )
  }

  const kept = groups.flatMap((group) => group.rows.filter((row) => row.keep))
  const missing = kept.filter((row) => row.price.trim() === "").length

  async function publish() {
    if (!importId) return
    setError("")
    let categories
    try {
      categories = groups
        .map((group) => ({
          name: group.name,
          products: group.rows
            .filter((row) => row.keep)
            .map((row) => ({ name: row.name.trim(), description: row.description, price_centavos: pesosToCentavos(row.price) })),
        }))
        .filter((group) => group.products.length > 0)
    } catch {
      setError("Revisa los precios: usa solo números, por ejemplo 45 o 45.50")
      return
    }
    setBusy("publishing")
    try {
      await api(`/api/v1/businesses/${businessId}/imports/${importId}/publish`, {
        method: "POST",
        body: JSON.stringify({ categories, publish: true }),
      })
      const count = kept.length
      setGroups([])
      setImportId(null)
      setPreview([])
      onPublished(count)
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "No se pudo publicar")
    } finally {
      setBusy("")
    }
  }

  return (
    <div className="importer">
      <input
        ref={input}
        className="visually-hidden"
        id="carta-fotos"
        type="file"
        accept="image/*"
        multiple
        onChange={(event) => void read(event.target.files)}
      />
      {groups.length === 0 ? (
        <label htmlFor="carta-fotos" className={busy === "reading" ? "drop reading" : "drop"} aria-busy={busy === "reading"}>
          {busy === "reading" ? (
            <>
              <span className="drop-title">Leyendo tu carta…</span>
              <span className="drop-sub">Tarda unos segundos. Sacamos platillos, categorías y precios.</span>
              {preview.length ? (
                <span className="drop-thumbs">
                  {preview.map((src) => <img key={src} src={src} alt="" />)}
                </span>
              ) : null}
            </>
          ) : (
            <>
              <span className="drop-title">{compact ? "Subir otra foto de la carta" : "Toma una foto de tu carta"}</span>
              <span className="drop-sub">O súbela desde tu galería. Hasta 5 fotos: una por página.</span>
            </>
          )}
        </label>
      ) : (
        <div className="draft">
          <p className="draft-head">
            Encontramos <strong>{kept.length} platillos</strong>.{" "}
            {missing > 0 ? `Falta el precio de ${missing}: escríbelo o quita el platillo.` : "Revisa los precios y publica."}
          </p>
          {groups.map((group, gi) => (
            <section key={`${group.name}-${gi}`} className="draft-group">
              <h3>{group.name}</h3>
              {group.rows.map((row) => (
                <div key={row.key} className={row.keep ? "draft-row" : "draft-row dropped"}>
                  <input
                    className="draft-name"
                    aria-label="Nombre del platillo"
                    value={row.name}
                    disabled={!row.keep}
                    onChange={(event) => update(gi, row.key, { name: event.target.value })}
                  />
                  <span className={row.keep && !row.price.trim() ? "draft-price needs" : "draft-price"}>
                    $
                    <input
                      aria-label={`Precio de ${row.name}`}
                      inputMode="decimal"
                      placeholder="—"
                      value={row.price}
                      disabled={!row.keep}
                      onChange={(event) => update(gi, row.key, { price: event.target.value.replace(/[^\d.,]/g, "") })}
                    />
                  </span>
                  <button type="button" className="chip" onClick={() => update(gi, row.key, { keep: !row.keep })}>
                    {row.keep ? "Quitar" : "Volver a poner"}
                  </button>
                </div>
              ))}
            </section>
          ))}
          <div className="actions">
            <button type="button" disabled={busy !== "" || missing > 0 || kept.length === 0} onClick={() => void publish()}>
              {busy === "publishing" ? "Publicando…" : `Publicar ${kept.length} platillos`}
            </button>
            <button type="button" className="quiet" disabled={busy !== ""} onClick={() => input.current?.click()}>
              Usar otra foto
            </button>
          </div>
        </div>
      )}
      {error ? <p className="error">{error}</p> : null}
    </div>
  )
}
