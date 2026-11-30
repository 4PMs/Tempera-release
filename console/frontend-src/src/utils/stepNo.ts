/** The number a person sees for a step: counted from 1. The server's `seq` starts at 0 and stays what links and anchors use. */
export const stepNo = (seq: number): number => seq + 1;
