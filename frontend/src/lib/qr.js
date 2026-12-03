import QRCode from "qrcode";

export function statusPageHref(pass) {
  const token = String(pass || "").trim();
  if (!token || typeof window === "undefined") return "";
  const prefix = import.meta.env.PROD ? "/ticket/pass/" : "/pass/";
  return `${window.location.origin}${prefix}${encodeURIComponent(token)}`;
}

export function qrSvg(text) {
  const qr = QRCode.create(String(text || ""), { errorCorrectionLevel: "M" });
  const size = qr.modules.size;
  let path = "";
  for (let row = 0; row < size; row += 1) {
    for (let col = 0; col < size; col += 1) {
      if (qr.modules.get(row, col)) path += `M${col} ${row}h1v1H${col}z`;
    }
  }
  const quiet = 4;
  const dim = size + quiet * 2;
  return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="${-quiet} ${-quiet} ${dim} ${dim}" width="100%" height="100%" shape-rendering="crispEdges" aria-hidden="true"><path fill="#091f2b" d="${path}"/></svg>`;
}
