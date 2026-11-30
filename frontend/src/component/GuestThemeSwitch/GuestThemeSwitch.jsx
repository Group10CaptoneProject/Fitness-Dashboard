import { useEffect, useState } from "react";
import { Moon, Sun } from "lucide-react";
import {
  applyTheme,
  getStoredTheme,
  saveTheme,
} from "../../utils/theme";
import styles from "./GuestThemeSwitch.module.css";

function GuestThemeSwitch() {
  const [theme, setTheme] = useState(getStoredTheme);

  useEffect(() => {
    applyTheme(theme);
  }, [theme]);

  function toggleTheme() {
    const nextTheme = theme === "dark" ? "light" : "dark";

    setTheme(nextTheme);
    saveTheme(nextTheme);
    applyTheme(nextTheme);
  }

  return (
    <div className={styles.themeSwitchWrapper}>
      <span className={styles.themeSwitchLabel}>
        {theme === "dark" ? "Dark mode" : "Light mode"}
      </span>

      <button
        type="button"
        role="switch"
        aria-checked={theme === "dark"}
        aria-label="Dark mode"
        className={styles.themeSwitch}
        onClick={toggleTheme}
      >
        <span className={styles.themeThumb}>
          {theme === "dark" ? (
            <Moon size={14} />
          ) : (
            <Sun size={14} />
          )}
        </span>
      </button>
    </div>
  );
}

export default GuestThemeSwitch;