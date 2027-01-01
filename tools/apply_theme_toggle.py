from pathlib import Path

root = Path(__file__).resolve().parents[1]
html = root / "frontend" / "index.html"
source = html.read_text(encoding="utf-8")

replacements = [
    (
        """    .iconbtn {
      width: 42px; height: 42px; border: 0; border-radius: 50%;
      background: transparent; color: var(--on-surface-variant);
      cursor: pointer; font-size: 19px;
    }
    .iconbtn:hover { background: var(--surface-high); }""",
        """    /* Keep the icon button square and preserve a 48px touch target. */
    .theme-toggle {
      width: 48px;
      min-width: 48px;
      height: 48px;
      padding: 0;
    }"""
    ),
    (
        """      <button class="iconbtn" id="themeToggle" type="button" aria-label="切换深色主题" title="切换主题">☾</button>""",
        """      <button variant="icon" class="theme-toggle" id="themeToggle" type="button"
        aria-label="切换深色主题" title="切换主题" aria-pressed="false">
        <svg id="themeIcon" aria-hidden="true" viewBox="0 0 24 24">
          <use href="./assets/icons/moon.svg#icon"></use>
        </svg>
      </button>"""
    ),
    (
        """        $("themeToggle").textContent = dark ? "☀" : "☾";
        $("themeToggle").setAttribute("aria-label", dark ? "切换浅色主题" : "切换深色主题");""",
        """        $("themeIcon").querySelector("use").setAttribute(
          "href", dark ? "./assets/icons/sun.svg#icon" : "./assets/icons/moon.svg#icon"
        );
        $("themeToggle").setAttribute("aria-pressed", String(dark));
        $("themeToggle").setAttribute("aria-label", dark ? "切换浅色主题" : "切换深色主题");"""
    )
]

for old, new in replacements:
    count = source.count(old)
    if count != 1:
        raise SystemExit(f"Expected exactly one match, found {count}; no file was changed.")
    source = source.replace(old, new, 1)

html.write_text(source, encoding="utf-8")
print("Updated frontend/index.html successfully.")
