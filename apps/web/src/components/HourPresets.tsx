import type { Hour } from "../api"

export type Preset = { id: string; title: string; detail: string; days: number[]; opens: string; closes: string }

export const presets: Preset[] = [
  { id: "diario", title: "Todos los días", detail: "8:00 a 22:00", days: [0, 1, 2, 3, 4, 5, 6], opens: "08:00", closes: "22:00" },
  { id: "lun-sab", title: "Lunes a sábado", detail: "9:00 a 19:00", days: [0, 1, 2, 3, 4, 5], opens: "09:00", closes: "19:00" },
  { id: "lun-vie", title: "Lunes a viernes", detail: "8:00 a 17:00", days: [0, 1, 2, 3, 4], opens: "08:00", closes: "17:00" },
  { id: "noche", title: "Por la noche", detail: "Todos los días, 18:00 a 23:59", days: [0, 1, 2, 3, 4, 5, 6], opens: "18:00", closes: "23:59" },
]

export function presetHours(preset: Preset): Hour[] {
  return preset.days.map((weekday) => ({ weekday, opens: preset.opens, closes: preset.closes }))
}

export function matchPreset(hours: Hour[]): string | null {
  for (const preset of presets) {
    const wanted = presetHours(preset)
    if (
      wanted.length === hours.length &&
      wanted.every((hour) => hours.some((h) => h.weekday === hour.weekday && h.opens === hour.opens && h.closes === hour.closes))
    ) {
      return preset.id
    }
  }
  return null
}

export function HourPresets({ selected, onChoose, busy }: { selected: string | null; onChoose: (preset: Preset) => void; busy?: boolean }) {
  return (
    <div className="choices" role="radiogroup" aria-label="Horario">
      {presets.map((preset) => (
        <button
          key={preset.id}
          type="button"
          role="radio"
          aria-checked={selected === preset.id}
          className="choice"
          disabled={busy}
          onClick={() => onChoose(preset)}
        >
          <strong>{preset.title}</strong>
          <span>{preset.detail}</span>
        </button>
      ))}
    </div>
  )
}
