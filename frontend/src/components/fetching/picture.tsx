/** A picture that the app keeps, or has just loaded. */
export function Picture({ src, alt, className = "max-h-40" }: { src: string; alt: string; className?: string }) {
  // eslint-disable-next-line @next/next/no-img-element -- it's private, and has its right size already
  return <img src={src} alt={alt} className={`h-auto min-h-11 w-auto max-w-full min-w-11 rounded-md border bg-white object-contain ${className}`} />;
}
