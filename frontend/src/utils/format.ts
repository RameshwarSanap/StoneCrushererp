/**
 * Formatting helpers aligned with Indian Stone Crusher ERP defaults:
 * INR (₹), en-IN grouping, Asia/Kolkata timezone, and standard industrial units.
 */

const inrFormatter = new Intl.NumberFormat("en-IN", {
  style: "currency",
  currency: "INR",
  minimumFractionDigits: 2,
  maximumFractionDigits: 2,
});

const dateFormatterIN = new Intl.DateTimeFormat("en-IN", {
  timeZone: "Asia/Kolkata",
  day: "2-digit",
  month: "short",
  year: "numeric",
});

export function formatINR(value: string | number): string {
  const num = typeof value === "string" ? Number(value) : value;
  if (!Number.isFinite(num)) {
    return "₹0.00";
  }
  return inrFormatter.format(num);
}

export function formatQuantity(
  value: string | number,
  unit: "MT" | "kg" | "L" | "km" | "hrs",
  decimals = 3,
): string {
  const num = typeof value === "string" ? Number(value) : value;
  if (!Number.isFinite(num)) {
    return `0 ${unit}`;
  }
  return `${new Intl.NumberFormat("en-IN", {
    minimumFractionDigits: decimals,
    maximumFractionDigits: decimals,
  }).format(num)} ${unit}`;
}

export function formatDateIN(isoDate: string | Date): string {
  const date = typeof isoDate === "string" ? new Date(isoDate) : isoDate;
  if (Number.isNaN(date.getTime())) {
    return "—";
  }
  return dateFormatterIN.format(date);
}
