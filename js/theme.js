// Runs before first paint so a saved choice does not flash.
try {
  const saved = localStorage.getItem("sac-theme");
  if (saved === "light" || saved === "dark") document.documentElement.dataset.theme = saved;
} catch { /* storage blocked: follow the device */ }
