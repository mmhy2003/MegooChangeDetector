// Makes the app's icons from the logo. Run it after changing docs/design/logo.svg:
//   pnpm icons
import { mkdir } from "node:fs/promises";
import sharp from "sharp";

const BACKGROUND = "#0B4550";
const out = process.argv[2] ?? "public/icons";

/** The M from docs/design/logo.svg, `scale` times as large, around the middle of its 96 × 96 box. */
function logo({ corners = 0, scale = 1, background = BACKGROUND, colours = ["#fff", "#FFB71B"] }) {
  const move = 48 * (1 - scale);
  return Buffer.from(`<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 96 96" width="96" height="96">
    <rect width="96" height="96" rx="${corners}" fill="${background}"/>
    <g transform="translate(${move} ${move}) scale(${scale})" fill="none" stroke-width="12" stroke-linecap="round" stroke-linejoin="round">
      <path stroke="${colours[0]}" d="M23 73V35L42 57"/>
      <path stroke="${colours[1]}" d="M54 47L73 25V63"/>
    </g>
  </svg>`);
}

const icons = {
  "icon-192": [192, { corners: 22 }],
  "icon-512": [512, { corners: 22 }],
  // Android cuts these to its own shape, so the colour fills everything and the M stays clear of the edge.
  "maskable-512": [512, { scale: 0.82 }],
  // iPhones round the corners themselves.
  "apple-180": [180, {}],
  // Android shows only the shape, in one colour.
  "badge-96": [96, { background: "none", colours: ["#fff", "#fff"], scale: 1.25 }],
};

await mkdir(out, { recursive: true });
for (const [name, [size, look]] of Object.entries(icons)) {
  await sharp(logo(look), { density: (72 * size) / 96 }).resize(size, size).png({ compressionLevel: 9 }).toFile(`${out}/${name}.png`);
}
