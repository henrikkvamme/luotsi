import type { MachineReport } from "./machine-checks.ts";

export const allMachineChecks: readonly { readonly run: () => MachineReport }[] = [];
