const stored = (): string => {
  try {
    return localStorage.getItem("al_contract") ?? "";
  } catch {
    return "";
  }
};

export const ENV_ADDRESS: string = (import.meta.env.VITE_CONTRACT_ADDRESS ?? "").trim();
export const RPC_URL: string = (import.meta.env.VITE_RPC_URL ?? "").trim();
export const EXPLORER_URL: string = (import.meta.env.VITE_EXPLORER_URL ?? "").trim();
// Studio Next by default. 61999 is the public Studio network after the fee upgrade.
export const CHAIN_ID: number = Number((import.meta.env.VITE_CHAIN_ID ?? "").trim() || "61997");

export function getContractAddress(): string {
  return ENV_ADDRESS || stored();
}

export function saveContractAddress(address: string): void {
  try {
    localStorage.setItem("al_contract", address.trim());
  } catch {
    /* storage can be unavailable; the address then lasts for this visit only */
  }
}
