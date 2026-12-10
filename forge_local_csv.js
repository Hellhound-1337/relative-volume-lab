"use strict";
const file = document.querySelector("#file");
const csv = document.querySelector("#csv");
const status = document.querySelector("#load-state");
let sequence = 0;
file.addEventListener("change", async () => {
  const ticket = ++sequence;
  const item = file.files[0];
  if (!item) return;
  if (item.size > 128000) {
    status.textContent = "CSV is too large; the previous input was kept.";
    return;
  }
  try {
    const value = new TextDecoder("utf-8",{fatal:true,ignoreBOM:true}).decode(await item.arrayBuffer());
    if (ticket !== sequence) return;
    const loaded = value.replace(/^\uFEFF/,"");
    const firstRow = loaded.split(/\r?\n/,3)[1];
    csv.value = loaded;
    document.querySelector("#source").value = "operator";
    if (firstRow) {
      const cols = firstRow.split(",");
      for (const [i,id] of ["feed","symbol","series","unit"].entries()) {
        if (/^[a-zA-Z0-9][a-zA-Z0-9_.-]{0,31}$/.test(cols[i] || "")) document.getElementById(id).value = cols[i];
      }
    }
    status.textContent = "File loaded locally. Confirm the series and enter the requested UTC as-of.";
  } catch (_) {
    if (ticket === sequence) status.textContent = "File is not valid UTF-8. The previous input was kept.";
  }
});
