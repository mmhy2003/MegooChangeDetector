import type { MetadataRoute } from "next";

/** What a phone or computer needs to install the app. `orientation` is left out so that it can unfold. */
export default function manifest(): MetadataRoute.Manifest {
  return {
    id: "/",
    start_url: "/",
    name: "MegooChangeDetector",
    short_name: "Megoo",
    description: "Watches web pages and tells you when something you care about changes.",
    display: "standalone",
    background_color: "#F4F7F7",
    theme_color: "#F4F7F7",
    icons: [
      { src: "/icons/icon-192.png", sizes: "192x192", type: "image/png" },
      { src: "/icons/icon-512.png", sizes: "512x512", type: "image/png" },
      { src: "/icons/maskable-512.png", sizes: "512x512", type: "image/png", purpose: "maskable" },
      { src: "/icons/badge-96.png", sizes: "96x96", type: "image/png", purpose: "monochrome" },
    ],
  };
}
