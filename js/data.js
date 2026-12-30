const FILES = ["meta", "cells", "presence", "flows", "demand", "outlets", "gaps", "spaces", "validation"];

/** Folder with the data. `?data=` may only name a folder inside this site. */
export function dataFolder() {
  const base = new URL("./", document.baseURI);
  const asked = new URLSearchParams(location.search).get("data");
  if (asked && /^[A-Za-z0-9_-][A-Za-z0-9_./-]*$/.test(asked) && !asked.includes("..") && !asked.includes("//")) {
    const url = new URL(asked.replace(/\/?$/, "/"), base);
    if (url.origin === base.origin && url.href.startsWith(base.href)) return url;
  }
  return new URL("data/site/", base);
}

export async function load() {
  const folder = dataFolder();
  const got = await Promise.allSettled(FILES.map(async (name) => {
    const r = await fetch(new URL(name + ".json", folder), { cache: "no-cache" });
    if (!r.ok) throw new Error(`${name}.json: ${r.status}`);
    return r.json();
  }));
  const data = {}, missing = [];
  got.forEach((g, i) => {
    if (g.status === "fulfilled" && g.value) data[FILES[i]] = g.value;
    else missing.push(FILES[i] + ".json");
  });
  data.missing = missing;
  if (!data.meta || !data.cells || !data.cells.ids?.length) return { ok: false, missing };
  data.spaces ??= [];
  data.outlets ??= [];
  return { ok: true, data };
}
