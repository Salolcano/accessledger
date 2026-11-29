import { createClient, isSuccessful } from "genlayer-js";
import * as chains from "genlayer-js/chains";
import { CHAIN_ID, EXPLORER_URL, RPC_URL, getContractAddress } from "./config";

// genlayer-js 2.x. Types are kept loose on purpose so a minor SDK change does not break the build.
// eslint-disable-next-line @typescript-eslint/no-explicit-any
type AnyClient = any;
type Eip1193 = { request: (args: { method: string; params?: unknown[] }) => Promise<unknown> };

function wallet(): Eip1193 | undefined {
  return (globalThis as unknown as { ethereum?: Eip1193 }).ethereum;
}

// The chain definition carries the chain id, RPC and consensus addresses together, so it is
// looked up by chain id instead of being assembled by hand.
let cachedChain: Record<string, unknown> | null = null;
export function getChain(): Record<string, unknown> {
  if (cachedChain) return cachedChain;
  const all = Object.values(chains as unknown as Record<string, unknown>) as Array<{ id?: number } | null>;
  const hit = all.find((c) => c && typeof c === "object" && c.id === CHAIN_ID);
  if (!hit) {
    throw new Error(
      `The installed genlayer-js has no network with chain id ${CHAIN_ID}. Studio Next needs genlayer-js 2.x (the release candidate, then 2.0.0).`,
    );
  }
  cachedChain = RPC_URL
    ? { ...(hit as object), rpcUrls: { default: { http: [RPC_URL] } } }
    : (hit as Record<string, unknown>);
  return cachedChain;
}

const hexChainId = () => "0x" + CHAIN_ID.toString(16);

export async function connectWallet(): Promise<string> {
  const eth = wallet();
  if (!eth) throw new Error("No wallet found. Install MetaMask or another browser wallet.");
  const accounts = (await eth.request({ method: "eth_requestAccounts" })) as string[];
  if (!accounts?.[0]) throw new Error("No account selected in your wallet.");
  const chain = getChain() as {
    name?: string;
    nativeCurrency?: unknown;
    rpcUrls?: { default?: { http?: string[] } };
  };
  try {
    await eth.request({ method: "wallet_switchEthereumChain", params: [{ chainId: hexChainId() }] });
  } catch {
    const rpc = (chain.rpcUrls?.default?.http ?? [])[0];
    await eth.request({
      method: "wallet_addEthereumChain",
      params: [
        {
          chainId: hexChainId(),
          chainName: chain.name ?? "GenLayer",
          nativeCurrency: chain.nativeCurrency ?? { name: "GEN", symbol: "GEN", decimals: 18 },
          rpcUrls: rpc ? [rpc] : [],
          blockExplorerUrls: EXPLORER_URL ? [EXPLORER_URL] : [],
        },
      ],
    });
  }
  return accounts[0];
}

// Reads never need the user's wallet.
let readClient: AnyClient = null;
function reader(): AnyClient {
  if (!readClient) readClient = createClient({ chain: getChain() as never });
  return readClient;
}

function requireAddress(): `0x${string}` {
  const address = getContractAddress();
  if (!/^0x[0-9a-fA-F]{40}$/.test(address)) {
    throw new Error("Add the deployed contract address first.");
  }
  return address as `0x${string}`;
}

export async function read<T>(functionName: string, args: unknown[] = []): Promise<T> {
  const result = await reader().readContract({
    address: requireAddress(),
    functionName,
    args,
    stateStatus: "accepted",
  });
  return JSON.parse(String(result)) as T;
}

/** Thrown when a transaction id exists but we could not confirm its outcome. Never retry blindly. */
export class PendingTxError extends Error {
  hash: string;
  constructor(hash: string, cause: unknown) {
    super(`Transaction ${hash} was submitted but its result could not be confirmed yet.`);
    this.name = "PendingTxError";
    this.hash = hash;
    (this as { cause?: unknown }).cause = cause;
  }
}

/** Thrown when the transaction was decided but the contract call itself failed. */
export class TxFailedError extends Error {
  hash: string;
  constructor(hash: string, detail: string) {
    super(`The contract rejected this action (${detail}).`);
    this.name = "TxFailedError";
    this.hash = hash;
  }
}

// Transactions from one account must be signed one at a time: wait for each submission to
// return before signing the next. Finalization is not awaited here.
let queue: Promise<unknown> = Promise.resolve();
function inOrder<T>(job: () => Promise<T>): Promise<T> {
  const run = queue.then(job, job);
  queue = run.catch(() => undefined);
  return run;
}

export function write(account: string, functionName: string, args: unknown[]): Promise<string> {
  return inOrder(async () => {
    if (!account) throw new Error("No account set. Connect your wallet first.");
    const client: AnyClient = createClient({
      chain: getChain() as never,
      account: account as `0x${string}`,
      provider: wallet() as never,
    });
    const call = { address: requireAddress(), functionName, args };

    // 1) Estimate the fee. This simulates the write, so contract rules (quotas, limits, access)
    //    fail here with a readable message before any fee is spent.
    // 2) Submit with the estimated fee deposit.
    const estimate = await client.estimateTransactionFeesForWrite(call);
    const fees: Record<string, unknown> = {
      distribution: estimate.distribution,
      feeValue: estimate.feeValue,
    };
    if (estimate.messageAllocations) fees.messageAllocations = estimate.messageAllocations;
    const hash: string = await client.writeContract({ ...call, fees });

    // From here on a transaction id exists: failures must resume tracking, not resubmit.
    let tx: AnyClient;
    try {
      tx = await client.waitForDecision({ hash });
    } catch (e) {
      throw new PendingTxError(hash, e);
    }
    if (!isSuccessful(tx)) {
      throw new TxFailedError(hash, `${tx?.statusName ?? "unknown status"} / ${tx?.txExecutionResultName ?? "no result"}`);
    }
    return hash;
  });
}
