import { MARKS } from "../assets/providerMarks.ts";
import { brandOf } from "../lib/brands.ts";

const COLOUR = import.meta.glob<string>("../assets/logos/*.svg", {
  eager: true,
  query: "?url",
  import: "default",
});

/**
 * The provider's logo beside its name. Decorative (the name is always written next to it), so
 * hidden from assistive technology. Single-colour marks follow the text colour in both themes;
 * logos whose original is in colour (Gemini, Google, Vertex AI, Azure, Bedrock) keep it.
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
        {MARKS[brand.slug].paths.map((d) => (
          <path key={d} d={d} fillRule="evenodd" />
        ))}
      </svg>
    );
  }
  return (
    <img
      aria-hidden
      alt=""
      src={COLOUR[`../assets/logos/${brand.file}.svg`]}
      width={size}
      height={size}
      data-logo={brand.file}
      className={`shrink-0 ${className}`}
    />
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
