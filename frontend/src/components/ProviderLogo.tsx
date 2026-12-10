import { MARKS } from "../assets/providerMarks.ts";
import { brandOf } from "../lib/brands.ts";

// Official files the owner may add (assets/logos/NOTICE.md); absent ones fall back to a tile.
const OFFICIAL = import.meta.glob<string>("../assets/logos/*.svg", {
  eager: true,
  query: "?url",
  import: "default",
});
const official = (file: string): string | undefined => OFFICIAL[`../assets/logos/${file}.svg`];

/**
 * The provider's logo beside its name. Decorative (the name is always written next to it), so
 * hidden from assistive technology. Single colour: it follows the text colour in both themes.
 */
export function ProviderLogo({
  provider,
  size = 16,
  className = "",
}: {
  provider: string;
  size?: number;
  className?: string;
}) {
  const brand = brandOf(provider);
  const box = `inline-flex shrink-0 items-center justify-center ${className}`;
  if (!brand) return <span aria-hidden className={box} style={{ width: size, height: size }} />;
  if (brand.kind === "mark") {
    return (
      <svg
        aria-hidden
        data-logo={brand.slug}
        viewBox="0 0 24 24"
        width={size}
        height={size}
        className={`shrink-0 fill-current ${className}`}
      >
        <path d={MARKS[brand.slug].path} />
      </svg>
    );
  }
  const src = official(brand.file);
  if (src)
    return (
      <img
        aria-hidden
        alt=""
        src={src}
        width={size}
        height={size}
        data-logo={brand.file}
        className={`shrink-0 object-contain ${className}`}
      />
    );
  return (
    <span
      aria-hidden
      data-logo={`${brand.file}-tile`}
      className={`${box} rounded-[4px] border border-line font-mono leading-none font-medium text-muted`}
      style={{ width: size, height: size, fontSize: Math.round(size * 0.42) }}
    >
      {brand.letters}
    </span>
  );
}

/**
 * Logo and name on one line, aligned on the text's centre. With `reserve`, a name without a
 * logo keeps an empty slot so it lines up with the names above and below it.
 */
export function ProviderName({
  provider,
  label,
  size = 16,
  reserve = false,
}: {
  provider: string;
  label?: string;
  size?: number;
  reserve?: boolean;
}) {
  if (!reserve && !brandOf(provider)) return <>{label ?? provider}</>;
  return (
    <span className="inline-flex min-w-0 items-center gap-2 align-middle">
      <ProviderLogo provider={provider} size={size} />
      <span className="min-w-0">{label ?? provider}</span>
    </span>
  );
}
