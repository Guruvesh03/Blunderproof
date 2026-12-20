import type { PracticeDifficulty } from "../lib/api";
import styles from "./OpponentStrengthSelector.module.css";

export const DEFAULT_OPPONENT_ELO_MIN = 1320;
export const DEFAULT_OPPONENT_ELO_MAX = 3190;

const FALLBACK_PRESETS: Array<{ id: string; label: string; approx: string; uci_elo: number | null }> = [
  { id: "beginner", label: "Beginner", approx: "~900", uci_elo: null },
  { id: "casual", label: "Casual", approx: "~1350", uci_elo: 1350 },
  { id: "club", label: "Intermediate", approx: "~1650", uci_elo: 1650 },
  { id: "strong", label: "Advanced", approx: "~2000", uci_elo: 2000 },
  { id: "master", label: "Expert", approx: "Full", uci_elo: null },
];

interface OpponentStrengthSelectorProps {
  idPrefix: string;
  difficulties: PracticeDifficulty[];
  difficulty: string;
  customElo: number | null;
  onChange: (nextDifficulty: string, nextCustomElo: number | null) => void;
  disabled?: boolean;
}

function splitPresetLabel(raw: string): { name: string; approx: string } {
  const match = raw.match(/^(.*?)\s*\(([^)]+)\)\s*$/);
  if (match) {
    return { name: match[1].trim(), approx: match[2].trim() };
  }
  return { name: raw, approx: "" };
}

export function OpponentStrengthSelector({
  idPrefix,
  difficulties,
  difficulty,
  customElo,
  onChange,
  disabled = false,
}: OpponentStrengthSelectorProps) {
  const eloMin = difficulties[0]?.elo_min ?? DEFAULT_OPPONENT_ELO_MIN;
  const eloMax = difficulties[0]?.elo_max ?? DEFAULT_OPPONENT_ELO_MAX;

  const presets =
    difficulties.length > 0
      ? difficulties.map((d) => {
          const parsed = splitPresetLabel(d.label);
          return {
            id: d.id,
            label: parsed.name,
            approx: parsed.approx || (d.uci_elo ? `~${d.uci_elo}` : "Full"),
            uci_elo: d.uci_elo,
          };
        })
      : FALLBACK_PRESETS;

  const isCustomActive = customElo !== null;
  const isCustomOutOfRange =
    isCustomActive && (customElo < eloMin || customElo > eloMax);

  function handlePresetClick(presetId: string) {
    onChange(presetId, null);
  }

  function handleToggleCustom() {
    if (isCustomActive) {
      onChange(difficulty || "club", null);
    } else {
      const preset = presets.find((p) => p.id === difficulty);
      const seedElo =
        preset?.uci_elo && preset.uci_elo >= eloMin && preset.uci_elo <= eloMax
          ? preset.uci_elo
          : 1500;
      onChange(difficulty || "club", seedElo);
    }
  }

  return (
    <div className={styles.root}>
      <div
        className={styles.presetGrid}
        role="radiogroup"
        aria-label="Computer opponent strength"
      >
        {presets.map((p) => {
          const active = !isCustomActive && difficulty === p.id;
          return (
            <button
              key={p.id}
              type="button"
              role="radio"
              aria-checked={active}
              disabled={disabled}
              className={
                active
                  ? `${styles.presetBtn} ${styles.presetBtnActive}`
                  : styles.presetBtn
              }
              onClick={() => handlePresetClick(p.id)}
            >
              <span className={styles.presetName}>{p.label}</span>
              <span className={styles.presetElo}>{p.approx}</span>
            </button>
          );
        })}
      </div>

      <div className={styles.customRow}>
        <label className={styles.hint} htmlFor={`${idPrefix}-custom-toggle`}>
          <input
            id={`${idPrefix}-custom-toggle`}
            type="checkbox"
            checked={isCustomActive}
            disabled={disabled}
            onChange={handleToggleCustom}
            style={{ marginRight: "6px" }}
          />
          Custom Stockfish ELO
        </label>

        {isCustomActive && (
          <div className={styles.customControls}>
            <input
              id={`${idPrefix}-custom-elo`}
              type="number"
              className={`input mono ${styles.customInput}`}
              aria-label="Custom Stockfish ELO"
              min={eloMin}
              max={eloMax}
              step={10}
              disabled={disabled}
              value={customElo}
              onChange={(e) => {
                const parsed = Number(e.target.value);
                if (Number.isFinite(parsed)) {
                  onChange(difficulty || "club", Math.round(parsed));
                }
              }}
            />
            <span className={`mono ${styles.hint}`}>
              {eloMin}–{eloMax}
            </span>
          </div>
        )}
      </div>

      {isCustomOutOfRange && (
        <span className={styles.errorText}>
          Supported Stockfish UCI_Elo range is <span className="mono">{eloMin}–{eloMax}</span>.
          Use the Beginner preset for weaker play (~900).
        </span>
      )}
    </div>
  );
}
