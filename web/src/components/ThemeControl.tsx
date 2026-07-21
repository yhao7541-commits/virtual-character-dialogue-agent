import {
  setThemePreference,
  useThemeState,
  type ThemePreference,
} from "../stores/themeStore";

const options: ReadonlyArray<{ value: ThemePreference; label: string; symbol: string }> = [
  { value: "system", label: "跟随系统", symbol: "◐" },
  { value: "light", label: "浅色", symbol: "☼" },
  { value: "dark", label: "深色", symbol: "☾" },
];

export function ThemeControl({ name = "theme" }: { name?: string }) {
  const { preference } = useThemeState();

  return (
    <fieldset className="theme-control">
      <legend>外观</legend>
      <div className="theme-control__options">
        {options.map((option) => (
          <label key={option.value}>
            <input
              checked={preference === option.value}
              name={name}
              onChange={() => setThemePreference(option.value)}
              type="radio"
              value={option.value}
            />
            <span aria-hidden="true" className="theme-control__symbol">
              {option.symbol}
            </span>
            <span className="theme-control__text">{option.label}</span>
          </label>
        ))}
      </div>
    </fieldset>
  );
}
