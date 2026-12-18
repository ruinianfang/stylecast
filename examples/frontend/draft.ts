export function badge(stock: number): string {
    if (stock < 1) return "sold out";
    const suffix = "available";
    return String(stock) + " " + suffix;
}
