// The light over the city: colors for the map at each time of day, blended between a few fixed hours.
// Sun times are for an ordinary spring or fall day.
const KEYS = [
  //  hour  land       water      park       building   minor      major      label      halo       sky low    sky high   night (0-1)
  [4.0, "#16262f", "#0c1b26", "#17302f", "#22353f", "#2a404b", "#38525e", "#a8bfc6", "#13222a", "#1b2f48", "#0a1526", 1],
  [5.9, "#2b3a48", "#1d3244", "#2a4140", "#394a58", "#445766", "#566b7a", "#c2d0d6", "#243240", "#8a6b86", "#25365c", .8],
  [7.0, "#dfc9bb", "#8fb0bd", "#b5b897", "#d2b5a6", "#f1ded0", "#fdeee0", "#4c4248", "#f4e3d6", "#ffc59a", "#7f9fc6", .12],
  [8.6, "#eae9e0", "#9fc6d2", "#c7d9b0", "#d9d6ca", "#fbfaf5", "#ffffff", "#3c4a4d", "#f6f5ee", "#d6ecf1", "#7fb8dc", 0],
  [16.4, "#ebe7da", "#9cc3d0", "#c6d6aa", "#dad3c1", "#fbf8ef", "#ffffff", "#3f494a", "#f6f3e8", "#dcecec", "#74aed6", 0],
  [18.3, "#e9c9a0", "#93a9b8", "#b9b684", "#d9ae82", "#f7dfbf", "#ffeed2", "#4d3f3c", "#f3dcbc", "#ffb35c", "#8a93bd", .1],
  [19.4, "#5b5666", "#3f5069", "#55605c", "#6c6474", "#787083", "#8f8597", "#ece4e6", "#4b4857", "#d9748a", "#3d4676", .6],
  [20.8, "#1c2c37", "#10212e", "#1c3535", "#293c48", "#31474f", "#415a66", "#b4c8ce", "#17262f", "#2a3a60", "#0f1b33", 1],
  [28.0, "#16262f", "#0c1b26", "#17302f", "#22353f", "#2a404b", "#38525e", "#a8bfc6", "#13222a", "#1b2f48", "#0a1526", 1],
];
const NAMES = ["land", "water", "park", "building", "minor", "major", "label", "halo", "skyLow", "skyHigh"];
const rgb = (h) => [1, 3, 5].map((i) => parseInt(h.slice(i, i + 2), 16));
const PARSED = KEYS.map((k) => [k[0], ...k.slice(1, 11).map(rgb), k[11]]);

export function lightAt(minute) {
  const h = minute / 60;
  let i = PARSED.findIndex((k) => k[0] > h);
  if (i < 1) i = i === 0 ? 1 : PARSED.length - 1;
  const a = PARSED[i - 1], b = PARSED[i], f = Math.min(1, Math.max(0, (h - a[0]) / (b[0] - a[0])));
  const out = { night: a[11] + (b[11] - a[11]) * f };
  NAMES.forEach((n, j) => { out[n] = `rgb(${a[j + 1].map((v, c) => Math.round(v + (b[j + 1][c] - v) * f)).join(",")})`; });
  return out;
}
export const SUNRISE = 415, SUNSET = 1140;
