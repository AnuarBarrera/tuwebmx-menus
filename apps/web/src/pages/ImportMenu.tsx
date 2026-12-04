import { BackLink } from "../BackLink"
import { useEffect, useState, type FormEvent } from "react"
import { api, pesosToCentavos, type Membership } from "../api"

type DraftProduct = {
  name: string
  description: string | null
  price_minor: number | null
  currency?: string
  warnings?: string[]
}

type DraftCategory = {
  name: string
  products: DraftProduct[]
}

type ImportResult = {
  id: string
  status: string
  result_json: { categories: DraftCategory[] }
}

type EditedProduct = {
  name: string
  description: string | null
  priceInput: string
}

type EditedCategory = {
  name: string
  products: EditedProduct[]
}

function draftToEdited(categories: DraftCategory[]): EditedCategory[] {
  return categories.map((category) => ({
    name: category.name,
    products: category.products.map((product) => ({
      name: product.name,
      description: product.description,
      priceInput: product.price_minor === null ? "" : String(product.price_minor / 100),
    })),
  }))
}

export function ImportMenu() {
  const [businessId, setBusinessId] = useState<string | null>(null)
  const [importId, setImportId] = useState<string | null>(null)
  const [draft, setDraft] = useState<EditedCategory[]>([])
  const [error, setError] = useState("")
  const [loading, setLoading] = useState(false)
  const [published, setPublished] = useState(false)

  useEffect(() => {
    api<{ memberships: Membership[] }>("/api/v1/me")
      .then((me) => {
        const first = me.memberships[0]
        if (first) setBusinessId(first.business_id)
      })
      .catch((reason) => setError(reason instanceof Error ? reason.message : "No se pudo cargar la sesión"))
  }, [])

  async function upload(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!businessId) return
    setError("")
    setLoading(true)
    setPublished(false)
    const form = event.currentTarget
    const files = form.elements.namedItem("images") as HTMLInputElement
    if (!files.files?.length) {
      setError("Selecciona al menos una imagen")
      setLoading(false)
      return
    }
    const formData = new FormData()
    for (const file of files.files) {
      formData.append("images", file)
    }
    try {
      const result = await api<ImportResult>(`/api/v1/businesses/${businessId}/imports`, {
        method: "POST",
        body: formData,
      })
      setImportId(result.id)
      setDraft(draftToEdited(result.result_json.categories))
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "No se pudo importar")
    } finally {
      setLoading(false)
    }
  }

  async function publish(publishNow: boolean) {
    if (!businessId || !importId) return
    setError("")
    const categories = draft.map((category) => ({
      name: category.name,
      products: category.products.map((product) => {
        let price_centavos: number | null = null
        if (product.priceInput.trim() !== "") {
          try {
            price_centavos = pesosToCentavos(product.priceInput)
          } catch (reason) {
            throw reason
          }
        }
        return {
          name: product.name,
          description: product.description,
          price_centavos,
        }
      }),
    }))
    try {
      await api(`/api/v1/businesses/${businessId}/imports/${importId}/publish`, {
        method: "POST",
        body: JSON.stringify({ categories, publish: publishNow }),
      })
      if (publishNow) setPublished(true)
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "No se pudo publicar")
    }
  }

  function updatePrice(categoryIndex: number, productIndex: number, value: string) {
    setDraft((current) =>
      current.map((category, ci) =>
        ci === categoryIndex
          ? {
              ...category,
              products: category.products.map((product, pi) =>
                pi === productIndex ? { ...product, priceInput: value } : product,
              ),
            }
          : category,
      ),
    )
  }

  if (!businessId && !error) {
    return (
      <main className="shell">
        <p>Cargando…</p>
      </main>
    )
  }

  return (
    <main className="shell">
      <BackLink to="/panel">Volver al panel</BackLink>
      <h1>Importar menú</h1>
      <p className="lede">Sube fotos de la carta para generar un borrador editable.</p>
      {error ? <p className="error">{error}</p> : null}
      {published ? <p>Menú publicado correctamente.</p> : null}
      <form onSubmit={upload} className="stack">
        <label>
          Imágenes de la carta
          <input type="file" name="images" accept="image/*" multiple required />
        </label>
        <button type="submit" disabled={loading || !businessId}>
          {loading ? "Procesando…" : "Subir y extraer"}
        </button>
      </form>
      {draft.length > 0 ? (
        <div className="stack">
          <h2>Borrador</h2>
          {draft.map((category, categoryIndex) => (
            <section className="category" key={`${category.name}-${categoryIndex}`}>
              <h2>{category.name}</h2>
              {category.products.map((product, productIndex) => (
                <article className="product" key={`${product.name}-${productIndex}`}>
                  <div className="row">
                    <strong className="name">{product.name}</strong>
                  </div>
                  {product.description ? <p>{product.description}</p> : null}
                  <label>
                    Precio en pesos
                    <input
                      inputMode="decimal"
                      placeholder="Sin precio detectado"
                      value={product.priceInput}
                      onChange={(event) => updatePrice(categoryIndex, productIndex, event.target.value)}
                    />
                  </label>
                </article>
              ))}
            </section>
          ))}
          <button type="button" onClick={() => void publish(true)}>
            Publicar en el catálogo
          </button>
        </div>
      ) : null}
    </main>
  )
}