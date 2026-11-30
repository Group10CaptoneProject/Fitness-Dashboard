
// Light / dark mode shared by every page.
//
// The current theme is stored locally so it remains active after logout.
// When a user logs in, their account theme is loaded from the backend
// and replaces the locally stored theme.
//
// This means:
// - Account A logs in with dark mode -> all pages become dark.
// - Account A logs out -> all guest pages remain dark.
// - Account B logs in with light mode -> all pages become light.
// - Account B logs out -> all guest pages remain light.

const THEME_KEY = "theme";

const DARK_PAGE_COLOR = "#0b1220";
const DARK_TEXT_COLOR = "#e5e9f2";

// Get the currently saved theme
export function getStoredTheme() {
  try {
    return localStorage.getItem(THEME_KEY) === "dark"
      ? "dark"
      : "light";
  } catch {
    return "light";
  }
}

// Keep this alias for existing guest-page imports.
export const getGuestTheme = getStoredTheme;

// Save the currently selected theme
export function saveTheme(theme) {
  const selectedTheme = theme === "dark" ? "dark" : "light";

  try {
    localStorage.setItem(THEME_KEY, selectedTheme);
  } catch {
    // The theme still applies until the page is closed.
  }
}

// Keep this alias for existing guest-page imports.
export const saveGuestTheme = saveTheme;

// Apply theme globally
export function applyTheme(theme) {
  const dark = theme === "dark";
  const root = document.documentElement;

  root.setAttribute("data-theme", dark ? "dark" : "light");
  root.style.colorScheme = dark ? "dark" : "light";
  root.style.backgroundColor = dark ? DARK_PAGE_COLOR : "";

  if (document.body) {
    document.body.style.backgroundColor = dark
      ? DARK_PAGE_COLOR
      : "";

    document.body.style.color = dark
      ? DARK_TEXT_COLOR
      : "";
  }
}

// Load the logged-in user's theme from the backend
export async function getAccountTheme(apiUrl, headers) {
  const response = await fetch(`${apiUrl}/profile/theme`, {
    method: "GET",
    headers,
  });

  if (!response.ok) {
    throw new Error("Could not load your theme preference.");
  }

  const data = await response.json();

  const accountTheme = data.theme === "dark" ? "dark" : "light";

  // Save the account's theme as the current theme.
  saveTheme(accountTheme);
  applyTheme(accountTheme);

  return accountTheme;
}

// Keep this name for existing App.jsx and Profile.jsx imports.
export const fetchAccountTheme = getAccountTheme;

// Save the logged-in user's theme to the backend
export async function saveAccountTheme(apiUrl, headers, theme) {
  const selectedTheme = theme === "dark" ? "dark" : "light";

  const response = await fetch(`${apiUrl}/profile/theme`, {
    method: "PATCH",
    headers: {
      ...headers,
      "Content-Type": "application/json",
    },
    body: JSON.stringify({
      theme: selectedTheme,
    }),
  });

  if (!response.ok) {
    throw new Error("Could not save your theme preference.");
  }

  const data = await response.json();

  // Keep the local theme synchronized with the account theme.
  saveTheme(selectedTheme);
  applyTheme(selectedTheme);

  return data;
}

// Apply the last saved theme when the app starts
applyTheme(getStoredTheme());

if (document.readyState === "loading") {
  document.addEventListener(
    "DOMContentLoaded",
    () => applyTheme(getStoredTheme()),
    { once: true }
  );
}
