// Gera static/pedagio-pix.svg a partir do "copia e cola" do Pix que está no bloco PEDAGIO do app.py.
// Uso: node ferramentas/qr_pix.mjs   (precisa da pasta whatsapp/node_modules; instale com: npm install --prefix whatsapp)
import { readFileSync, writeFileSync } from "node:fs";
import { createRequire } from "node:module";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const raiz = join(dirname(fileURLToPath(import.meta.url)), "..");
const QRCode = createRequire(join(raiz, "whatsapp", "package.json"))("qrcode");
const m = /"copia_e_cola":\s*"([^"]+)"/.exec(readFileSync(join(raiz, "app.py"), "utf8"));
if (!m) { console.error("Não achei o copia e cola no app.py."); process.exit(1); }
const svg = await QRCode.toString(m[1], { type: "svg", errorCorrectionLevel: "M", margin: 2, color: { dark: "#000000", light: "#ffffff" } });
writeFileSync(join(raiz, "static", "pedagio-pix.svg"), svg);
console.log("QR do Pix gerado em static/pedagio-pix.svg (" + m[1].length + " caracteres no código).");
